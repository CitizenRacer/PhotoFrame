#pragma once
#include <stdbool.h>
#include <string.h>

// Store each pair in one NVS record so a failed save cannot mix old and new fields.
typedef struct { char ssid[33], password[64]; } wifi_profile;

static inline bool profile_valid(const wifi_profile *p) {
    if (p->ssid[32] || p->password[63] || !p->ssid[0] || strlen(p->password)<8)
        return false;
    return true;
}

// The form posts a slot byte, SSID and password separated by newlines. Literal
// spaces, plus signs, ampersands and UTF-8 bytes must reach the radio unchanged.
static inline bool parse_profile(char *body, size_t n, wifi_profile *p) {
    if (n<12 || n>98 || (body[0]!='0' && body[0]!='1') || body[1]!='\n' ||
        memchr(body, 0, n) || memchr(body, '\r', n)) return false;
    char *sep = memchr(body+2, '\n', n-2);
    if (!sep || sep-body-2>32) return false;
    size_t len = n-(sep+1-body);
    if (len>63 || memchr(sep+1, '\n', len)) return false;
    memset(p, 0, sizeof *p);
    memcpy(p->ssid, body+2, sep-body-2);
    memcpy(p->password, sep+1, len);
    return profile_valid(p);
}
