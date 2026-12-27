// One bounded exchange per wake. Failures leave the existing pigment untouched.
#include <string.h>
#include <time.h>
#include "driver/gpio.h"
#include "esp_event.h"
#include "esp_heap_caps.h"
#include "esp_netif_sntp.h"
#include "esp_sleep.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "microlink.h"
#include "nvs_flash.h"
#include "receiver.h"

bool panel_show(const uint8_t *pixels);
static char auth[192];
static uint32_t server_ip;
static int64_t deadline;

static bool get(nvs_handle_t settings, const char *key, char *buf, size_t capacity) {
    return nvs_get_str(settings, key, buf, &capacity) == ESP_OK;
}

static bool connect_wifi(nvs_handle_t settings) {
    // Try work first and home second. Keep Wi-Fi configuration in RAM so
    // switching networks does not rewrite the driver's flash on every wake.
    esp_netif_t *station = esp_netif_create_default_wifi_sta();
    wifi_init_config_t init = WIFI_INIT_CONFIG_DEFAULT();
    if (!station || esp_wifi_init(&init) || esp_wifi_set_storage(WIFI_STORAGE_RAM) ||
        esp_wifi_set_mode(WIFI_MODE_STA) || esp_wifi_start()) return false;
    for (int i=0; i<2; i++) {
        char ssid[33], pass[65];
        if (!get(settings, i ? "ssid1" : "ssid0", ssid, sizeof ssid) ||
            !get(settings, i ? "pass1" : "pass0", pass, sizeof pass)) continue;
        wifi_config_t cfg = {0};
        memcpy(cfg.sta.ssid, ssid, strlen(ssid));
        memcpy(cfg.sta.password, pass, strlen(pass));
        cfg.sta.threshold.authmode = WIFI_AUTH_WPA2_PSK;
        cfg.sta.sae_pwe_h2e = WPA3_SAE_PWE_BOTH;
        if (esp_wifi_set_config(WIFI_IF_STA, &cfg) || esp_wifi_connect()) continue;
        for (int j=0; j<80; j++) {
            vTaskDelay(pdMS_TO_TICKS(200));
            esp_netif_ip_info_t info;
            if (!esp_netif_get_ip_info(station, &info) && info.ip.addr) return true;
        }
        esp_wifi_disconnect();
    }
    return false;
}

static bool network(void) {
    // Preserve the MicroLink identity on errors. Never auto-erase NVS.
    if (nvs_flash_init() || nvs_flash_init_partition("settings") ||
        esp_netif_init() || esp_event_loop_create_default()) return false;
    nvs_handle_t settings;
    if (nvs_open_from_partition("settings", "frame", NVS_READONLY, &settings)) return false;
    char ip[16];
    bool ok = get(settings, "server", ip, sizeof ip) &&
              get(settings, "auth", auth, sizeof auth);
    if (ok) {
        server_ip = microlink_parse_ip(ip);
        ok = (server_ip & 0xffc00000u) == 0x64400000u && connect_wifi(settings);
    }
    nvs_close(settings);
    if (!ok) return false;
    // Certificate validation requires wall time. RTC survives timer sleep.
    if (time(NULL) < 1735689600) {
        esp_sntp_config_t cfg = ESP_NETIF_SNTP_DEFAULT_CONFIG("pool.ntp.org");
        if (esp_netif_sntp_init(&cfg) ||
            esp_netif_sntp_sync_wait(pdMS_TO_TICKS(20000))) return false;
    }
    return true;
}

static int tunnel_read(void *socket, uint8_t *dst, size_t n) {
    // Bound both idle time and total transfer time, even on a slow relay.
    if (esp_timer_get_time() >= deadline) return -1;
    return microlink_tcp_recv(socket, dst, n, 12000);
}

static void retire_key(void) {
    // Once registered, the persistent node identity is enough for later boots.
    // Remove the one-use key from logical settings without wiping Wi-Fi.
    nvs_handle_t settings;
    if (auth[0] && microlink_has_stored_credentials() &&
        !nvs_open_from_partition("settings", "frame", NVS_READWRITE, &settings)) {
        if (!nvs_set_str(settings, "auth", "")) nvs_commit(settings);
        nvs_close(settings);
    }
}

static bool download(uint8_t *pixels) {
    microlink_config_t config = {
        .auth_key=auth, .device_name="photo-frame", .enable_derp=true,
        .enable_stun=true, .enable_disco=true, .max_peers=CONFIG_ML_MAX_PEERS,
        .priority_peer_ip=server_ip, .wifi_tx_power_dbm=13
    };
    microlink_t *client = microlink_init(&config);
    if (!client || microlink_start(client)) return false;
    deadline = esp_timer_get_time() + 90000000LL;
    bool valid = false;
    while (esp_timer_get_time() < deadline) {
        vTaskDelay(pdMS_TO_TICKS(500));
        if (!microlink_is_connected(client)) continue;
        microlink_tcp_socket_t *socket = microlink_tcp_connect(client, server_ip, 8080, 8000);
        if (!socket) continue;
        valid = receive_frame(tunnel_read, socket, pixels, FRAME_BYTES);
        microlink_tcp_close(socket);
        break;
    }
    if (microlink_is_connected(client)) retire_key();
    microlink_stop(client);
    return valid;
}

void app_main(void) {
    // Allocate before starting the network to avoid PSRAM fragmentation.
    uint8_t *pixels = heap_caps_malloc(FRAME_BYTES, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    bool ok = pixels && network() && download(pixels);
    esp_wifi_stop();
    if (ok) ok = panel_show(pixels);
    printf("PhotoFrame: %s\n", ok ? "display updated" : "update failed, retry in 15 min");
    esp_sleep_enable_timer_wakeup((ok ? 10800ULL : 900ULL) * 1000000ULL);
    // KEY1 (active low, external pull-up) requests an early retry.
    esp_sleep_enable_ext0_wakeup(GPIO_NUM_2, 0);
    esp_deep_sleep_start();
}
