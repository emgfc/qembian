/* Darwin UNIX stream adapter. Preserve the existing little-endian HB framing.
 * Include after syborg_hostbridge.h. Only one in-flight message per direction.
 */
#ifndef SYBORG_HB_STREAM_H
#define SYBORG_HB_STREAM_H
#include <errno.h>
#include <string.h>
#include <sys/socket.h>

typedef struct HbStream {
    unsigned char rx[HB_MAX_MSG], tx[HB_MAX_MSG];
    unsigned have, sent, size;
} HbStream;

static inline ssize_t hb_stream_read(HbStream *st, int fd, unsigned char *out)
{
    for (;;) {
        unsigned target = HB_HDR;
        if (st->have >= HB_HDR) {
            HbHeader h;
            hb_decode(st->rx, &h);
            if (h.length > HB_MAX_PAYLOAD) {
                errno = EMSGSIZE;
                return -1;
            }
            target += h.length;
            if (st->have == target) {
                memcpy(out, st->rx, target);
                st->have = 0;
                return target;
            }
        }
        ssize_t n = recv(fd, st->rx + st->have, target - st->have, MSG_DONTWAIT);
        if (n <= 0) {
            return n;
        }
        st->have += n;
    }
}

static inline ssize_t hb_stream_send(HbStream *st, int fd, const unsigned char *buf, unsigned size)
{
    if (size < HB_HDR || size > HB_MAX_MSG || (st->size && st->size != size)) {
        errno = EPROTO;
        return -1;
    }
    if (!st->size) {
        st->size = size;
        memcpy(st->tx, buf, size);
    }
    while (st->sent < size) {
        ssize_t n = send(fd, st->tx + st->sent, size - st->sent, MSG_DONTWAIT | MSG_NOSIGNAL);
        if (n < 0 && errno == EINTR) {
            continue;
        }
        if (n <= 0) {
            return n;
        }
        st->sent += n;
    }
    st->sent = st->size = 0;
    return size;
}
#endif
