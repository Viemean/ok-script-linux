#include <errno.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include <spa/param/video/format-utils.h>
#include <pipewire/pipewire.h>

#include "../simd/bgrx_to_bgr24.h"

/*
 * Gamescope PipeWire SHM BGRx -> BGR 捕获上下文。
 * 回调中仅保存 BGRx 原始帧（按需在消费者读取时才直写 BGR 到输出缓冲），
 * 避免对未被消费的帧空转转码，也避免 Python 端多余的整帧拷贝。
 */
typedef struct {
    struct pw_thread_loop *loop;
    struct pw_stream *stream;
    struct spa_video_info format;
    pthread_mutex_t mu;
    pthread_cond_t cv;
    uint8_t *buf;
    size_t buf_cap;
    int width;
    int height;
    int src_stride;
    uint64_t seq;
    int ready;
    int active;
    int running;
    int disconnected;
    uint64_t min_interval_ns;
    uint64_t last_copy_ns;
} PwCap;

static void on_state_changed(void *userdata, enum pw_stream_state old_state,
                             enum pw_stream_state new_state, const char *error) {
    (void)old_state;
    (void)error;
    PwCap *cap = (PwCap *)userdata;
    if (new_state == PW_STREAM_STATE_ERROR || new_state == PW_STREAM_STATE_UNCONNECTED) {
        pthread_mutex_lock(&cap->mu);
        cap->disconnected = 1;
        pthread_cond_broadcast(&cap->cv);
        pthread_mutex_unlock(&cap->mu);
    }
}

static void on_param_changed(void *userdata, uint32_t id, const struct spa_pod *param) {
    PwCap *cap = (PwCap *)userdata;
    if (!param || id != SPA_PARAM_Format)
        return;
    if (spa_format_parse(param, &cap->format.media_type, &cap->format.media_subtype) < 0)
        return;
    if (cap->format.media_type != SPA_MEDIA_TYPE_video ||
        cap->format.media_subtype != SPA_MEDIA_SUBTYPE_raw)
        return;
    if (spa_format_video_raw_parse(param, &cap->format.info.raw) < 0)
        return;

    int w = (int)cap->format.info.raw.size.width;
    int h = (int)cap->format.info.raw.size.height;
    if (w <= 0 || h <= 0)
        return;

    pthread_mutex_lock(&cap->mu);
    size_t need = (size_t)w * (size_t)h * 4;
    if (need > cap->buf_cap) {
        uint8_t *nb = (uint8_t *)realloc(cap->buf, need);
        if (nb) {
            cap->buf = nb;
            cap->buf_cap = need;
        }
    }
    cap->width = w;
    cap->height = h;
    cap->src_stride = w * 4;
    pthread_mutex_unlock(&cap->mu);
}

static void on_process(void *userdata) {
    PwCap *cap = (PwCap *)userdata;
    struct pw_buffer *b = pw_stream_dequeue_buffer(cap->stream);
    if (!b)
        return;

    struct spa_buffer *buf = b->buffer;
    struct spa_data *d = &buf->datas[0];
    if (cap->active && d->data && d->chunk && d->chunk->size > 0) {
        int w = cap->width;
        int h = cap->height;
        int src_stride = (int)d->chunk->stride;
        if (src_stride <= 0 && h > 0)
            src_stride = (int)(d->chunk->size / (uint32_t)h);

        if (w > 0 && h > 0 && src_stride >= w * 4) {
            const uint8_t *src = (const uint8_t *)d->data + d->chunk->offset;
            int row_bytes = w * 4;
            size_t need = (size_t)row_bytes * (size_t)h;
            struct timespec ts;
            clock_gettime(CLOCK_MONOTONIC, &ts);
            uint64_t now_ns = (uint64_t)ts.tv_sec * 1000000000ULL + (uint64_t)ts.tv_nsec;

            pthread_mutex_lock(&cap->mu);
            int skip = cap->ready && cap->min_interval_ns > 0 &&
                       now_ns >= cap->last_copy_ns &&
                       (now_ns - cap->last_copy_ns) < cap->min_interval_ns;
            if (!skip && cap->buf && cap->buf_cap >= need) {
                if (src_stride == row_bytes) {
                    memcpy(cap->buf, src, need);
                } else {
                    for (int y = 0; y < h; y++) {
                        memcpy(cap->buf + (size_t)y * (size_t)row_bytes,
                               src + (size_t)y * (size_t)src_stride,
                               (size_t)row_bytes);
                    }
                }
                cap->src_stride = row_bytes;
                cap->last_copy_ns = now_ns;
                cap->seq++;
                cap->ready = 1;
                pthread_cond_broadcast(&cap->cv);
            }
            pthread_mutex_unlock(&cap->mu);
        }
    }
    pw_stream_queue_buffer(cap->stream, b);
}

static const struct pw_stream_events stream_events = {
    PW_VERSION_STREAM_EVENTS,
    .state_changed = on_state_changed,
    .param_changed = on_param_changed,
    .process = on_process,
};

PwCap *pwcap_open(uint32_t target_id) {
    static int inited = 0;
    if (!inited) {
        pw_init(NULL, NULL);
        inited = 1;
    }

    PwCap *cap = (PwCap *)calloc(1, sizeof(PwCap));
    if (!cap)
        return NULL;
    pthread_mutex_init(&cap->mu, NULL);
    pthread_cond_init(&cap->cv, NULL);
    cap->running = 1;
    cap->active = 1;

    cap->loop = pw_thread_loop_new("ok-pwcap", NULL);
    if (!cap->loop) {
        free(cap);
        return NULL;
    }

    pw_thread_loop_lock(cap->loop);
    struct pw_properties *props = pw_properties_new(
        PW_KEY_MEDIA_TYPE, "Video",
        PW_KEY_MEDIA_CATEGORY, "Capture",
        PW_KEY_MEDIA_ROLE, "Screen",
        NULL);
    cap->stream = pw_stream_new_simple(
        pw_thread_loop_get_loop(cap->loop),
        "ok-script-pwcap",
        props,
        &stream_events,
        cap);
    if (!cap->stream) {
        pw_thread_loop_unlock(cap->loop);
        pw_thread_loop_destroy(cap->loop);
        free(cap);
        return NULL;
    }

    uint8_t pod_buf[1024];
    struct spa_pod_builder b = SPA_POD_BUILDER_INIT(pod_buf, sizeof(pod_buf));
    const struct spa_pod *params[1];
    params[0] = (const struct spa_pod *)spa_pod_builder_add_object(
        &b,
        SPA_TYPE_OBJECT_Format, SPA_PARAM_EnumFormat,
        SPA_FORMAT_mediaType, SPA_POD_Id(SPA_MEDIA_TYPE_video),
        SPA_FORMAT_mediaSubtype, SPA_POD_Id(SPA_MEDIA_SUBTYPE_raw),
        SPA_FORMAT_VIDEO_format, SPA_POD_CHOICE_ENUM_Id(3,
            SPA_VIDEO_FORMAT_BGRx,
            SPA_VIDEO_FORMAT_BGRx,
            SPA_VIDEO_FORMAT_BGRA));

    int res = pw_stream_connect(
        cap->stream,
        PW_DIRECTION_INPUT,
        target_id,
        (enum pw_stream_flags)(PW_STREAM_FLAG_AUTOCONNECT | PW_STREAM_FLAG_MAP_BUFFERS),
        params, 1);
    if (res < 0) {
        pw_stream_destroy(cap->stream);
        pw_thread_loop_unlock(cap->loop);
        pw_thread_loop_destroy(cap->loop);
        free(cap);
        return NULL;
    }

    pw_thread_loop_start(cap->loop);
    pw_thread_loop_unlock(cap->loop);
    return cap;
}

int pwcap_get_latest(PwCap *cap, uint8_t *out, size_t out_cap,
                     int *out_w, int *out_h, uint64_t *out_seq) {
    if (!cap || !out)
        return -1;
    pthread_mutex_lock(&cap->mu);
    if (!cap->ready || cap->disconnected) {
        int rc = cap->disconnected ? -1 : 0;
        pthread_mutex_unlock(&cap->mu);
        return rc;
    }
    int w = cap->width;
    int h = cap->height;
    size_t need = (size_t)w * (size_t)h * 3;
    if (out_cap < need) {
        *out_w = w;
        *out_h = h;
        pthread_mutex_unlock(&cap->mu);
        return -2;
    }
    ok_pack_bgrx_to_bgr(cap->buf, cap->src_stride, out, w, h);
    *out_w = w;
    *out_h = h;
    *out_seq = cap->seq;
    pthread_mutex_unlock(&cap->mu);
    return 1;
}

int pwcap_wait_frame(PwCap *cap, uint64_t last_seq, uint8_t *out, size_t out_cap,
                     int *out_w, int *out_h, uint64_t *out_seq, int timeout_ms) {
    if (!cap || !out)
        return -1;
    struct timespec ts;
    clock_gettime(CLOCK_REALTIME, &ts);
    ts.tv_sec += timeout_ms / 1000;
    ts.tv_nsec += (long)(timeout_ms % 1000) * 1000000L;
    if (ts.tv_nsec >= 1000000000L) {
        ts.tv_sec += 1;
        ts.tv_nsec -= 1000000000L;
    }

    pthread_mutex_lock(&cap->mu);
    while (cap->running && !cap->disconnected && (!cap->ready || cap->seq == last_seq)) {
        if (pthread_cond_timedwait(&cap->cv, &cap->mu, &ts) == ETIMEDOUT) {
            pthread_mutex_unlock(&cap->mu);
            return 0;
        }
    }
    if (!cap->running || cap->disconnected || !cap->ready) {
        pthread_mutex_unlock(&cap->mu);
        return -1;
    }
    int w = cap->width;
    int h = cap->height;
    size_t need = (size_t)w * (size_t)h * 3;
    if (out_cap < need) {
        *out_w = w;
        *out_h = h;
        pthread_mutex_unlock(&cap->mu);
        return -2;
    }
    ok_pack_bgrx_to_bgr(cap->buf, cap->src_stride, out, w, h);
    *out_w = w;
    *out_h = h;
    *out_seq = cap->seq;
    pthread_mutex_unlock(&cap->mu);
    return 1;
}

void pwcap_set_active(PwCap *cap, int active) {
    if (!cap)
        return;
    pthread_mutex_lock(&cap->mu);
    cap->active = active ? 1 : 0;
    pthread_mutex_unlock(&cap->mu);
}

void pwcap_set_max_fps(PwCap *cap, int max_fps) {
    if (!cap)
        return;
    pthread_mutex_lock(&cap->mu);
    /* 预留约 10% 裕量，避免 vsync 抖动导致帧率被误砍半。 */
    cap->min_interval_ns = (max_fps > 0) ? (900000000ULL / (uint64_t)max_fps) : 0ULL;
    pthread_mutex_unlock(&cap->mu);
}

int pwcap_is_connected(PwCap *cap) {
    if (!cap)
        return 0;
    pthread_mutex_lock(&cap->mu);
    int ok = cap->running && !cap->disconnected;
    pthread_mutex_unlock(&cap->mu);
    return ok;
}

void pwcap_close(PwCap *cap) {
    if (!cap)
        return;
    pthread_mutex_lock(&cap->mu);
    cap->active = 0;
    cap->running = 0;
    pthread_cond_broadcast(&cap->cv);
    pthread_mutex_unlock(&cap->mu);

    if (cap->loop && cap->stream) {
        /* 先优雅停流排空回调，避开 Gamescope pipewire.cpp destroy_buffer 竞态。 */
        pw_thread_loop_lock(cap->loop);
        pw_stream_set_active(cap->stream, false);
        pw_thread_loop_unlock(cap->loop);

        struct timespec pause = {0, 120000000L}; /* 120 ms drain */
        nanosleep(&pause, NULL);

        pw_thread_loop_lock(cap->loop);
        pw_stream_disconnect(cap->stream);
        pw_thread_loop_unlock(cap->loop);

        struct timespec settle = {0, 80000000L}; /* 80 ms settle */
        nanosleep(&settle, NULL);
    }

    if (cap->loop) {
        pw_thread_loop_stop(cap->loop);
        if (cap->stream)
            pw_stream_destroy(cap->stream);
        pw_thread_loop_destroy(cap->loop);
    }
    free(cap->buf);
    pthread_mutex_destroy(&cap->mu);
    pthread_cond_destroy(&cap->cv);
    free(cap);
}
