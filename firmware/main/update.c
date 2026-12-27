// Only the configured Tailscale peer can supply firmware. No HTTP listener
// or local button is required. Network failures leave the active slot alone.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "esp_app_desc.h"
#include "esp_heap_caps.h"
#include "esp_image_format.h"
#include "esp_ota_ops.h"
#include "esp_system.h"
#include "mbedtls/sha256.h"
#include "microlink.h"
#include "receiver.h"

#ifndef CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE
#error "PhotoFrame OTA needs rollback enabled"
#endif

static bool trial(void) {
    esp_ota_img_states_t state;
    return esp_ota_get_state_partition(esp_ota_get_running_partition(), &state)==ESP_OK &&
           state==ESP_OTA_IMG_PENDING_VERIFY;
}

// A trial must reach the photo server before it can replace the known-good
// image. If the network is down, prefer a conservative rollback.
void verify_trial(bool healthy) {
    if (!trial()) return;
    if (healthy && esp_ota_mark_app_valid_cancel_rollback()==ESP_OK) return;
    esp_ota_mark_app_invalid_rollback_and_reboot();
    esp_restart();
}

static bool version_number(const char *s, unsigned *value) {
    unsigned a,b,c;
    int used=0;
    if (!memchr(s,0,32) || sscanf(s,"%3u.%3u.%3u%n",&a,&b,&c,&used)!=3 ||
        s[used] || a>999 || b>999 || c>999) return false;
    *value=a*1000000+b*1000+c;
    return true;
}

static bool install(const uint8_t *bytes, size_t len, const esp_partition_t *dest) {
    // Stage in PSRAM and validate before erasing the previous backup.
    const esp_image_header_t *image=(const esp_image_header_t *)bytes;
    const esp_app_desc_t *app=(const esp_app_desc_t *)(bytes+sizeof *image+sizeof(esp_image_segment_header_t));
    unsigned offered, running;
    uint8_t hash[32];
    if (image->magic!=ESP_IMAGE_HEADER_MAGIC || image->chip_id!=ESP_CHIP_ID_ESP32S3 ||
        !image->hash_appended || app->magic_word!=ESP_APP_DESC_MAGIC_WORD ||
        strncmp(app->project_name,"photoframe",sizeof app->project_name) ||
        !version_number(app->version,&offered) ||
        !version_number(esp_app_get_description()->version,&running) || offered<=running ||
        mbedtls_sha256(bytes,len-32,hash,0) || memcmp(hash,bytes+len-32,32)) return false;

    // Do not repeatedly install a revision that the bootloader just rejected.
    const esp_partition_t *bad=esp_ota_get_last_invalid_partition();
    esp_app_desc_t previous;
    if (bad && !esp_ota_get_partition_description(bad,&previous) &&
        !memcmp(previous.app_elf_sha256,app->app_elf_sha256,32)) return false;

    esp_ota_handle_t handle;
    if (esp_ota_begin(dest,OTA_WITH_SEQUENTIAL_WRITES,&handle)) return false;
    for (size_t off=0; off<len; off+=4096) {
        size_t n=len-off>4096?4096:len-off;
        if (esp_ota_write(handle,bytes+off,n)) {
            esp_ota_abort(handle);
            return false;
        }
    }
    if (esp_ota_end(handle)) return false;
    esp_image_metadata_t meta={0};
    esp_partition_pos_t pos={.offset=dest->address,.size=dest->size};
    return !esp_image_verify(ESP_IMAGE_VERIFY,&pos,&meta) && meta.image_len==len &&
           !esp_ota_set_boot_partition(dest);
}

void check_update(microlink_t *client, uint32_t ip, read_fn reader) {
    // U reports a confirmed version. T is a trial handshake, never a receipt.
    uint8_t request[33]={trial()?'T':'U'}, reply[8];
    memcpy(request+1,esp_app_get_description()->version,32);
    microlink_tcp_socket_t *sock=microlink_tcp_connect(client,ip,8080,8000);
    if (!sock) return;
    bool ok=!microlink_tcp_send(sock,request,sizeof request) &&
            read_exact(reader,sock,reply,sizeof reply) && !memcmp(reply,"OTA1",4);
    if (!ok || trial()) {
        microlink_tcp_close(sock);
        if (ok) {
            verify_trial(true);
            check_update(client,ip,reader);
        }
        return;
    }
    size_t len=big32(reply+4);
    const esp_partition_t *dest=esp_ota_get_next_update_partition(NULL);
    uint8_t *buf=dest && len>=1024 && len<=dest->size ?
        heap_caps_malloc(len,MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT):NULL;
    bool received=buf && read_exact(reader,sock,buf,len);
    microlink_tcp_close(sock);
    bool ready=received && install(buf,len,dest);
    free(buf);
    if (ready) esp_restart();
}
