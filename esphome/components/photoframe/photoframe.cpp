// Outbound photo requests use Cloudflare mTLS and a private origin token.
#include "photoframe.h"
#include "esphome/core/application.h"
#include "esphome/core/log.h"
#include "esphome/components/wifi/wifi_component.h"
#include "esp_crt_bundle.h"
#include "esp_http_client.h"
#include "esp_https_ota.h"
#include "esp_ota_ops.h"
#include "esp_partition.h"
#include "esp_random.h"

#include "esphome/core/hal.h"
#include "esp_sleep.h"
#include "esp_timer.h"
#include "driver/rtc_io.h"
#include "nvs_flash.h"
#include "esp_heap_caps.h"
#include "rotation.h"
#include <memory>
#include <string>
#include <vector>

extern "C" bool panel_show(const uint8_t *);


namespace esphome::photoframe {
using std::string;
static const char *TAG="ambient";
static nvs_handle_t settings;


static string value(const char *key) {
  size_t size=0;
  if(nvs_get_str(settings,key,nullptr,&size) || !size || size>4096) return {};
  std::vector<char> buf(size);
  return nvs_get_str(settings,key,buf.data(),&size) ? "" : buf.data();
}

// Read only the descriptor until a newer matching release is available.
// IDF verifies the RSA signature before selecting the inactive OTA slot.
static int release(const char *s){
  unsigned a,b,c;
  int end=0;
  if(!memchr(s,0,32) || sscanf(s,"%3u.%3u.%3u%n",&a,&b,&c,&end)!=3 ||
     s[end] || a>999 || b>999 || c>999) return -1;
  return a*1000000+b*1000+c;
}
static void update(){
  esp_http_client_config_t http{};
  http.url="https://github.com/CitizenRacer/PhotoFrame/releases/download/ambient-ota/ambient.bin";
  http.crt_bundle_attach=esp_crt_bundle_attach;
  http.timeout_ms=10000;
  http.buffer_size=4096;
  http.buffer_size_tx=4096;
  esp_https_ota_config_t cfg{};
  cfg.http_config=&http;
  esp_https_ota_handle_t handle=nullptr;
  if(esp_https_ota_begin(&cfg,&handle)) return;
  esp_app_desc_t offered{};
  auto running=esp_app_get_description();
  esp_app_desc_t failed{};
  auto bad=esp_ota_get_last_invalid_partition();
  if(esp_https_ota_get_img_desc(handle,&offered) ||
     strncmp(offered.project_name,running->project_name,32) ||
     release(offered.version)<=release(running->version) ||
     (bad && !esp_ota_get_partition_description(bad,&failed) &&
      !memcmp(failed.app_elf_sha256,offered.app_elf_sha256,32))){
    esp_https_ota_abort(handle);
    return;
  }
  esp_err_t result;
  do { result=esp_https_ota_perform(handle); } while(result==ESP_ERR_HTTPS_OTA_IN_PROGRESS);
  if(result!=ESP_OK){ esp_https_ota_abort(handle); return; }
  if(esp_https_ota_finish(handle)==ESP_OK) esp_restart();
}

// The server sends the same PF01 wire format as the original frame. Share
// its exact CRC, palette checks and twelve-slot flash implementation.
#include "cache.h"
static RTC_DATA_ATTR cursor current;
static RTC_DATA_ATTR time_t planned;
static const esp_partition_t *store;

static bool load_bytes(size_t offset,void *dst,size_t n){
  return store && esp_partition_read(store,offset,dst,n)==ESP_OK;
}
static bool save_bytes(size_t offset,const void *src,size_t n){
  return store && esp_partition_write(store,offset,src,n)==ESP_OK;
}
static bool wipe_slot(size_t offset){
  return store && esp_partition_erase_range(store,offset,STRIDE)==ESP_OK;
}

struct Transfer { esp_http_client_handle_t http; int64_t deadline; };
static int read_body(void *ctx,uint8_t *dst,size_t n){
  auto *transfer=static_cast<Transfer *>(ctx);
  if(esp_timer_get_time()>transfer->deadline) return -1;
  return esp_http_client_read(transfer->http,reinterpret_cast<char *>(dst),n);
}

// Credentials are local to this HTTPS connection. Never send them to GitHub,
// a redirect, or a server whose certificate or hostname fails validation.
static bool fetch(uint8_t *pixels,bool ahead){
  auto cert=value("cert"),key=value("key"),token=value("origin");
  if(cert.empty() || key.empty() || token.size()!=64) return false;
  // USB provisioning stores PEM lines in one CSV-safe NVS string.
  for(auto &c:cert) if(c=='|') c='\n';
  for(auto &c:key) if(c=='|') c='\n';
  esp_http_client_config_t cfg{};
  cfg.url=ahead?"https://frame-api.koz2.net/v1/next":"https://frame-api.koz2.net/v1/current";
  cfg.crt_bundle_attach=esp_crt_bundle_attach;
  cfg.client_cert_pem=cert.c_str();
  cfg.client_key_pem=key.c_str();
  cfg.disable_auto_redirect=true;
  cfg.timeout_ms=15000;
  cfg.buffer_size=4096;
  auto http=esp_http_client_init(&cfg);
  if(!http) return false;
  Transfer transfer{http,esp_timer_get_time()+60000000LL};
  bool ok=false;
  if(!esp_http_client_set_header(http,"Authorization",("Bearer "+token).c_str()) &&
     !esp_http_client_open(http,0)){
    auto length=esp_http_client_fetch_headers(http);
    int status=esp_http_client_get_status_code(http);
    // Cloudflare may reframe a fixed-length response as chunked.
    if(status==200 && (length==FRAME_BYTES+12 || esp_http_client_is_chunked_response(http))){
      ok=receive_frame(read_body,&transfer,pixels,FRAME_BYTES);
      if(ok && esp_http_client_is_chunked_response(http)){
        char extra;
        ok=esp_http_client_read(http,&extra,1)==0 && esp_http_client_is_complete_data_received(http);
      }
    }
    if(!ok) ESP_LOGW(TAG,"Photo response unavailable or invalid (HTTP %d)",status);
  }
  esp_http_client_cleanup(http);
  return ok;
}

static void rotate(bool online){
  store=esp_partition_find_first(ESP_PARTITION_TYPE_DATA,esp_partition_subtype_t(0x40),"photos");
  if(store && store->size<SLOTS*STRIDE) store=nullptr;
  scan_cache();
  auto pixels=static_cast<uint8_t *>(heap_caps_malloc(FRAME_BYTES,MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT));
  if(!pixels) return;
  cursor next=current;
  bool fresh=online && fetch(pixels,false);
  if(fresh){
    uint32_t crc=frame_crc(pixels);
    next={remember(pixels,crc),crc,true};
    fresh=!current.valid || current.crc!=crc;
  }
  if(fresh || fallback(pixels,&next)){
    if(panel_show(pixels)){
      current=next;
      ESP_LOGI(TAG,"Displayed %s portrait",fresh?"new":"cached");
    }
  } else ESP_LOGW(TAG,"Keeping existing portrait");
  // Reuse the buffer only after the panel is done. Seed a spare on first contact.
  if(fresh && store && sequence<=1 && fetch(pixels,true)) remember(pixels,frame_crc(pixels));
  free(pixels);
}

// Keep TLS, flash writes and the slow pigment refresh off ESPHome's main loop.
static void work(void *arg){
  auto frame=static_cast<Frame *>(arg);
  if(frame->online) update();
  time_t now=time(nullptr);
  if(esp_sleep_get_wakeup_cause()!=ESP_SLEEP_WAKEUP_TIMER ||
     (now>=planned && scheduled_slot(now-now%1800))) rotate(frame->online);
  frame->done=true;
  vTaskDelete(nullptr);
}

void Frame::setup(){
  boot_=millis();
  rtc_gpio_deinit(GPIO_NUM_2);
  setenv("TZ","PST8PDT,M3.2.0/2,M11.1.0/2",1);
  tzset();
  if(nvs_flash_init_partition("settings") ||
     nvs_open_from_partition("settings","ambient",NVS_READONLY,&settings) ||
     value("portal").size()<12 || value("key").empty() || value("cert").empty() || value("origin").size()!=64){
    ESP_LOGW(TAG,"USB pairing required, radio disabled");
    done=true;
    return;
  }
  wifi::WiFiAP ap;
  ap.set_ssid("PhotoFrame-Setup");
  ap.set_password(value("portal"));
  auto radio=wifi::global_wifi_component;
  radio->set_ap(ap);
  radio->enable();
}

void Frame::loop(){
  if(done){
    App.safe_shutdown(1000);
    time_t now=time(nullptr);
    planned=next_wake(now);
    esp_sleep_enable_timer_wakeup(uint64_t(planned-now)*1000000ULL);
    esp_sleep_enable_ext0_wakeup(GPIO_NUM_2,0);
    esp_deep_sleep_start();
    return;
  }
  if(started_) return;
  auto radio=wifi::global_wifi_component;
  online=radio->is_connected() && time(nullptr)>=1735689600;
  // Allow setup on first boot or after a move. Bound battery use on timer wakes.
  uint32_t wait=esp_sleep_get_wakeup_cause()==ESP_SLEEP_WAKEUP_TIMER?45000:300000;
  if(!online && millis()-boot_<wait) return;
  started_=true;
  if(xTaskCreate(work,"ambient",16384,this,2,nullptr)!=pdPASS) done=true;
}
}
