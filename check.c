#include "receiver.h"
#include <stdio.h>
static int fragmented(void *ctx, uint8_t *p, size_t n) {
    return (int)fread(p, 1, n > 317 ? 317 : n, ctx);
}
int main(void) {
    static uint8_t pixels[FRAME_BYTES];
    return !receive_frame(fragmented, stdin, pixels, sizeof pixels);
}
