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
#include "esp_partition.h"
#include "esp_attr.h"
#include "rotation.h"
#include "cache.h"
#include "wifi_profile.h"
void verify_trial(bool healthy);
void check_update(microlink_t *client, uint32_t ip, read_fn reader);
bool setup_requested(void);
void run_portal(const char *password);
#include <stdlib.h>

bool panel_show(const uint8_t *pixels);
static const esp_partition_t *store;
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
        wifi_profile profile={0};
        size_t size=sizeof profile;
        // New profiles override USB settings left by earlier firmware versions.
        if (nvs_get_blob(settings,i?"wifi1":"wifi0",&profile,&size) || size!=sizeof profile) {
            if (!get(settings,i?"ssid1":"ssid0",profile.ssid,sizeof profile.ssid) ||
                !get(settings,i?"pass1":"pass0",profile.password,sizeof profile.password)) continue;
        }
        if (!profile_valid(&profile)) continue;
        wifi_config_t cfg = {0};
        memcpy(cfg.sta.ssid, profile.ssid, strlen(profile.ssid));
        memcpy(cfg.sta.password, profile.password, strlen(profile.password));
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
    char setup_key[64];
    bool held=setup_requested();
    // USB provisioning arms exactly one automatic setup session. After a
    // timeout, return to normal sleep until KEY1 is held deliberately.
    if (get(settings,"setup_key",setup_key,sizeof setup_key)) {
        if (!store || store->size < SLOTS*STRIDE || strlen(setup_key)<12) verify_trial(false);
        char first[4];
        bool initial=get(settings,"first",first,sizeof first) && !strcmp(first,"yes");
        if (held || initial) {
            nvs_close(settings);
            if (nvs_open_from_partition("settings","frame",NVS_READWRITE,&settings)) return false;
            if (initial && (nvs_erase_key(settings,"first") || nvs_commit(settings))) {
                nvs_close(settings);
                return false;
            }
            nvs_close(settings);
            run_portal(setup_key);
            return false;
        }
    }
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
    {
        esp_sntp_config_t cfg = ESP_NETIF_SNTP_DEFAULT_CONFIG("pool.ntp.org");
        if (esp_netif_sntp_init(&cfg) ||
            esp_netif_sntp_sync_wait(pdMS_TO_TICKS(8000))) return time(NULL) >= 1735689600;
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

// Flash resides outside the firmware and settings partitions. A missing or
// failed partition must not prevent display of a valid online photo.
static RTC_DATA_ATTR cursor current;
static RTC_DATA_ATTR time_t planned;
static bool load_bytes(size_t offset, void *dst, size_t n) {
    return store && esp_partition_read(store, offset, dst, n) == ESP_OK;
}
static bool save_bytes(size_t offset, const void *src, size_t n) {
    return store && esp_partition_write(store, offset, src, n) == ESP_OK;
}
static bool wipe_slot(size_t offset) {
    return store && esp_partition_erase_range(store, offset, STRIDE) == ESP_OK;
}

static bool fetch_frame(microlink_t *client, uint8_t *pixels, bool ahead) {
    microlink_tcp_socket_t *socket = microlink_tcp_connect(client, server_ip, 8080, 8000);
    if (!socket) return false;
    bool ok = microlink_tcp_send(socket, ahead ? "N" : "C", 1) == ESP_OK &&
              receive_frame(tunnel_read, socket, pixels, FRAME_BYTES);
    microlink_tcp_close(socket);
    return ok;
}

static bool download(uint8_t *pixels, cursor *next) {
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
        // Complete a queued update even if the album is temporarily empty.
        deadline = esp_timer_get_time() + 120000000LL;
        check_update(client, server_ip, tunnel_read);
        deadline = esp_timer_get_time() + 90000000LL;
        valid = fetch_frame(client, pixels, false);
        if (valid) {
            uint32_t crc = frame_crc(pixels);
            *next = (cursor){remember(pixels, crc), crc, true};
            // Seed a spare on the first successful connection. Never overwrite
            // the verified primary buffer with an incomplete prefetch.
            if (sequence <= 1 && store) {
                uint8_t *spare = heap_caps_malloc(FRAME_BYTES, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
                if (spare && fetch_frame(client, spare, true)) remember(spare, frame_crc(spare));
                free(spare);
            }
        }
        break;
    }
    if (microlink_is_connected(client)) retire_key();
    microlink_stop(client);
    return valid;
}

void app_main(void) {
    // Allocate before starting the network to avoid PSRAM fragmentation.
    uint8_t *pixels = heap_caps_malloc(FRAME_BYTES, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    setenv("TZ", "PST8PDT,M3.2.0/2,M11.1.0/2", 1);
    tzset();
    store = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, 0x40, "photos");
    scan_cache();
    cursor next = current;
    bool online = pixels && network();

    time_t now = time(NULL);
    // Natural timer wakes respect work hours. Cold boot and KEY1 permit
    // immediate commissioning and manual checks on a weekend.
    bool due = esp_sleep_get_wakeup_cause() != ESP_SLEEP_WAKEUP_TIMER ||
               (now >= planned && scheduled_slot(now - now%1800));
    bool fresh = due && online && download(pixels, &next);
    verify_trial(false); // A pending release failed its server check.
    esp_wifi_stop();
    if (fresh && current.valid && current.crc == next.crc) fresh = false;
    if (due && pixels && (fresh || fallback(pixels, &next))) {
        if (panel_show(pixels)) {
            current = next;
            printf("PhotoFrame: displayed %s portrait\n", fresh ? "online" : "cached");
        }
    }
    now = time(NULL);
    planned = next_wake(now);
    esp_sleep_enable_timer_wakeup((uint64_t)(planned-now) * 1000000ULL);
    // KEY1 requests an immediate refresh outside the regular schedule.
    esp_sleep_enable_ext0_wakeup(GPIO_NUM_2, 0);
    esp_deep_sleep_start();
}
