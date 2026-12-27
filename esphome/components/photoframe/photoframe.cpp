// All transfers originate here. Google credentials stay in the USB settings
// partition, outside the application binary and ESPHome preferences.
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
#include "esp_rom_crc.h"
#include "esphome/core/hal.h"
#include "esp_sleep.h"
#include "esp_timer.h"
#include "driver/rtc_io.h"
#include "nvs_flash.h"
#include "cJSON.h"
#include "rotation.h"
#include <memory>
#include <string>
#include <vector>

extern "C" bool panel_show(const uint8_t *);
extern "C" bool decode_photo(const uint8_t *, size_t, uint8_t *);

namespace esphome::photoframe {
using std::string;
static const char *TAG="ambient";
static constexpr size_t FRAME=960000, LIMIT=2*1024*1024;
static RTC_DATA_ATTR uint32_t last_id, spare_id, spare_crc;
static RTC_DATA_ATTR time_t cached_at, planned;
static nvs_handle_t settings;
static bool denied;

static string value(const char *key) {
  size_t size=0;
  if(nvs_get_str(settings,key,nullptr,&size) || !size || size>4096) return {};
  std::vector<char> buf(size);
  return nvs_get_str(settings,key,buf.data(),&size) ? "" : buf.data();
}

// URL encode both refresh tokens and opaque API identifiers.
static string escape(const string &input) {
  string out;
  for(unsigned char c:input){
    if(isalnum(c) || c=='-' || c=='_' || c=='.') out+=c;
    else {
      const char *hex="0123456789ABCDEF";
      out+='%'; out+=hex[c>>4]; out+=hex[c&15];
    }
  }
  return out;
}

// Never follow redirects carrying a token or print a signed URL. Accept only
// complete HTTPS responses, bounded separately for metadata and JPEGs.
static size_t request(const string &url, uint8_t *buf, size_t cap,
                      const string &bearer="", const string &form="") {
  esp_http_client_config_t cfg{};
  cfg.url=url.c_str();
  cfg.crt_bundle_attach=esp_crt_bundle_attach;
  cfg.disable_auto_redirect=true;
  cfg.timeout_ms=12000;
  cfg.buffer_size_tx=8192;
  auto http=esp_http_client_init(&cfg);
  if(!http) return 0;
  if(!bearer.empty()) esp_http_client_set_header(http,"Authorization",("Bearer "+bearer).c_str());
  if(!form.empty()){
    esp_http_client_set_method(http,HTTP_METHOD_POST);
    esp_http_client_set_header(http,"Content-Type","application/x-www-form-urlencoded");
  } else if(bearer.empty()) esp_http_client_set_header(http,"Accept","image/jpeg");
  size_t used=0;
  if(!esp_http_client_open(http,form.size()) &&
     (form.empty() || esp_http_client_write(http,form.data(),form.size())==(int)form.size())){
    auto len=esp_http_client_fetch_headers(http);
    int status=esp_http_client_get_status_code(http);
    if(status==401 || status==403 || (status==400 && !form.empty())) denied=true;
    if(status==200 && len>=0 && len<=(int64_t)cap){
      int64_t until=esp_timer_get_time()+45000000;
      while(used<cap && esp_timer_get_time()<until){
        int got=esp_http_client_read(http,(char *)buf+used,std::min(cap-used,size_t(4096)));
        if(got<=0) break;
        used+=got;
      }
      if(!esp_http_client_is_complete_data_received(http)) used=0;
    }
  }
  esp_http_client_cleanup(http);
  return used;
}

using Json=std::unique_ptr<cJSON,decltype(&cJSON_Delete)>;
static Json json(uint8_t *buf,const string &url,const string &token="",const string &form=""){
  size_t n=request(url,buf,128*1024,token,form);
  buf[n]=0;
  return Json(n?cJSON_Parse((char *)buf):nullptr,cJSON_Delete);
}
static cJSON *field(cJSON *obj,const char *name){return cJSON_GetObjectItemCaseSensitive(obj,name);}
static string str(cJSON *obj,const char *name){
  auto s=cJSON_GetStringValue(field(obj,name));
  return s?s:"";
}

// Google returns a curated page for the sources chosen during pairing.
// Keep only portrait stills and skip the image already on the panel.
struct Photo { string url; uint32_t id; };
static std::vector<Photo> list(uint8_t *buf) {
  std::vector<Photo> photos;
  auto auth=json(buf,"https://oauth2.googleapis.com/token","",
    "grant_type=refresh_token&client_id="+escape(value("client"))+
    "&client_secret="+escape(value("secret"))+"&refresh_token="+escape(value("refresh")));
  auto token=str(auth.get(),"access_token");
  if(token.empty()) return photos;
  auto page=json(buf,"https://photosambient.googleapis.com/v1/mediaItems?pageSize=50&deviceId="+
                  escape(value("device")),token);
  cJSON *item;
  cJSON_ArrayForEach(item,field(page.get(),"mediaItems")){
    auto file=field(item,"mediaFile"), meta=field(file,"mediaFileMetadata");
    auto width=cJSON_GetNumberValue(field(meta,"width"));
    auto height=cJSON_GetNumberValue(field(meta,"height"));
    auto url=str(file,"baseUrl"), id=str(item,"id");
    if(!(width>0 && width<height) || str(file,"mimeType").find("image/")!=0 ||
       id.empty() || url.find("https://")!=0) continue;
    auto host=url.substr(8,url.find('/',8)-8);
    const string suffix=".googleusercontent.com";
    if(host.size()<=suffix.size() || host.compare(host.size()-suffix.size(),suffix.size(),suffix)) continue;
    uint32_t hash=2166136261u;
    for(unsigned char c:id) hash=(hash^c)*16777619u;
    if(hash && hash!=last_id) photos.push_back({url+"=w1200-h1600-c",hash});
  }
  return photos;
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

// One short-lived spare survives deep sleep. The RTC commit marker is written
// last, so interrupted writes and cold boots never authorize stale pixels.
static void rotate(bool online){
  auto partition=esp_partition_find_first(ESP_PARTITION_TYPE_DATA,esp_partition_subtype_t(0x40),"photos");
  constexpr size_t span=0xeb000;
  auto pixels=(uint8_t *)heap_caps_malloc(FRAME,MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT);
  auto buf=online?(uint8_t *)heap_caps_malloc(LIMIT,MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT):nullptr;
  if(!pixels){free(buf);return;}
  auto photos=buf?list(buf):std::vector<Photo>{};
  uint32_t shown=0;
  unsigned tries=0;
  while(!photos.empty() && tries++<4){
    size_t i=esp_random()%photos.size();
    auto photo=photos[i];
    photos.erase(photos.begin()+i);
    if(photo.id==shown) continue;
    size_t n=request(photo.url,buf,LIMIT);
    if(!n || !decode_photo(buf,n,pixels)) continue;
    if(!shown){
      if(!panel_show(pixels)) break;
      last_id=shown=photo.id;
      ESP_LOGI(TAG,"Displayed new portrait");
      // Never prefetch across a night or weekend.
      if(!partition || next_wake(time(nullptr))-time(nullptr)>1800) break;
    } else {
      spare_id=0;
      if(!esp_partition_erase_range(partition,0,span) &&
         !esp_partition_write(partition,0,pixels,FRAME)){
        spare_crc=esp_rom_crc32_le(0,pixels,FRAME);
        cached_at=time(nullptr);
        spare_id=photo.id;
      }
      break;
    }
  }
  auto now=time(nullptr);
  if(partition && spare_id && (!shown || denied || now<cached_at || now-cached_at>=3300)){
    if(!shown && !denied && now>=cached_at && now-cached_at<3300 && spare_id!=last_id &&
       !esp_partition_read(partition,0,pixels,FRAME) && spare_crc==esp_rom_crc32_le(0,pixels,FRAME)
       && panel_show(pixels)){
      last_id=shown=spare_id;
      ESP_LOGI(TAG,"Displayed offline spare");
    }
    spare_id=0;
    esp_partition_erase_range(partition,0,span);
  }
  if(!shown) ESP_LOGW(TAG,"No usable new portrait, keeping current display");
  free(buf);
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
     value("portal").size()<12 || value("refresh").empty()){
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
