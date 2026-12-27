// Wi-Fi setup is available only over a physically triggered, isolated SoftAP.
// No station, Tailscale, cache reader or public web service runs in this mode.
#include "driver/gpio.h"
#include "driver/rtc_io.h"
#include "esp_http_server.h"
#include "esp_sleep.h"
#include "esp_wifi.h"
#include "esp_system.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "nvs.h"
#include "wifi_profile.h"

bool setup_requested(void) {
    // EXT0 leaves KEY1 attached to the RTC peripheral after a wake.
    rtc_gpio_deinit(GPIO_NUM_2);
    gpio_set_direction(GPIO_NUM_2, GPIO_MODE_INPUT);
    for (int i=0; i<100; i++) {
        if (gpio_get_level(GPIO_NUM_2)) return false;
        vTaskDelay(pdMS_TO_TICKS(50));
    }
    return true;
}

static const char page[] =
    "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width, initial-scale=1'>"
    "<title>PhotoFrame Wi-Fi</title><style>body{max-width:26rem;margin:8vh auto;padding:1rem;"
    "font:17px/1.5 system-ui;background:#f3f7f6;color:#143334}input,select,button{display:block;"
    "width:100%;box-sizing:border-box;padding:.7em;margin:.35em 0 1em;border:1px solid #799;"
    "border-radius:.5em;font:inherit}button{background:#165958;color:white}</style>"
    "<h1>PhotoFrame Wi-Fi</h1><p>Choose one network to replace. The other stays saved.</p>"
    "<form id=f autocomplete=off><label>Network<select id=slot><option value=0>Primary</option>"
    "<option value=1>Backup</option></select></label>"
    "<label>2.4 GHz network name<input id=ssid required maxlength=32 autocapitalize=none spellcheck=false></label>"
    "<label>Wi-Fi password<input id=pw type=password required minlength=8 maxlength=63 autocomplete=new-password></label>"
    "<button type=button id=save>Save and restart</button></form><p id=msg role=status></p>"
    "<script>const el=id=>document.getElementById(id);el('f').onsubmit=e=>e.preventDefault();"
    "el('save').onclick=async()=>{if(!el('f').reportValidity())return;el('save').disabled=true;"
    "try{let r=await fetch('/wifi',{method:'POST',headers:{'X-PhotoFrame':'setup'},"
    "body:['slot','ssid','pw'].map(k=>el(k).value).join('\\n')});el('msg').textContent=await r.text();"
    "if(r.ok){el('f').remove();return}}catch{el('msg').textContent='Connection closed. Check the frame.'}"
    "el('save').disabled=false}</script>";

static esp_err_t respond(httpd_req_t *req, const char *body) {
    httpd_resp_set_hdr(req, "Cache-Control", "no-store");
    httpd_resp_set_hdr(req, "X-Frame-Options", "DENY");
    return httpd_resp_sendstr(req, body);
}

static esp_err_t home(httpd_req_t *req) {
    return respond(req, page);
}

static TaskHandle_t owner;
static esp_err_t save_network(httpd_req_t *req) {
    // A custom header forces cross-origin scripts to preflight. No CORS is
    // allowed, and the literal Host check rejects DNS rebinding.
    char host[32], header[12], body[98];
    if (httpd_req_get_hdr_value_str(req,"Host",host,sizeof host) ||
        (strcmp(host,"192.168.4.1") && strcmp(host,"192.168.4.1:80")) ||
        httpd_req_get_hdr_value_str(req,"X-PhotoFrame",header,sizeof header) ||
        strcmp(header,"setup") || req->content_len>sizeof body)
        return httpd_resp_send_err(req,HTTPD_400_BAD_REQUEST,"Invalid request");
    size_t used=0;
    while (used<req->content_len) {
        int got=httpd_req_recv(req,body+used,req->content_len-used);
        if (got<=0) return ESP_FAIL;
        used+=got;
    }
    wifi_profile profile;
    if (!parse_profile(body,used,&profile))
        return httpd_resp_send_err(req,HTTPD_400_BAD_REQUEST,"Check network name (1-32 bytes) and password (8-63 bytes).");
    nvs_handle_t handle;
    esp_err_t err=nvs_open_from_partition("settings","frame",NVS_READWRITE,&handle);
    if (err==ESP_OK) {
        err=nvs_set_blob(handle,body[0]=='0'?"wifi0":"wifi1",&profile,sizeof profile);
        if (!err) err=nvs_commit(handle);
        nvs_close(handle);
    }
    if (err) return httpd_resp_send_err(req,HTTPD_500_INTERNAL_SERVER_ERROR,"Could not save settings.");
    esp_err_t sent=respond(req,"Saved. The frame will restart and try connecting now.");
    xTaskNotifyGive(owner);
    return sent;
}

void run_portal(const char *password) {
    // The password is chosen once via USB. No default or open AP fallback.
    if (strlen(password)<12 || strlen(password)>63) return;
    wifi_init_config_t init=WIFI_INIT_CONFIG_DEFAULT();
    wifi_config_t config={0};
    strcpy((char *)config.ap.ssid,"PhotoFrame-Setup");
    strcpy((char *)config.ap.password,password);
    config.ap.authmode=WIFI_AUTH_WPA2_PSK;
    config.ap.max_connection=1;
    config.ap.channel=6;
    if (!esp_netif_create_default_wifi_ap() || esp_wifi_init(&init) ||
        esp_wifi_set_storage(WIFI_STORAGE_RAM) || esp_wifi_set_mode(WIFI_MODE_AP) ||
        esp_wifi_set_config(WIFI_IF_AP,&config) || esp_wifi_start()) {
        esp_restart();
    }
    owner=xTaskGetCurrentTaskHandle();
    httpd_handle_t http;
    httpd_config_t cfg=HTTPD_DEFAULT_CONFIG();
    cfg.lru_purge_enable=true;
    cfg.stack_size=6144;
    httpd_uri_t root={.uri="/",.method=HTTP_GET,.handler=home};
    httpd_uri_t save={.uri="/wifi",.method=HTTP_POST,.handler=save_network};
    if (!httpd_start(&http,&cfg)) {
        if (!httpd_register_uri_handler(http,&root) && !httpd_register_uri_handler(http,&save)) {
            // Allow the success page to reach the phone before disconnecting.
            if (ulTaskNotifyTake(pdTRUE,pdMS_TO_TICKS(300000))) vTaskDelay(pdMS_TO_TICKS(1500));
        }
        httpd_stop(http);
    }
    esp_wifi_stop();
    esp_restart();
}
