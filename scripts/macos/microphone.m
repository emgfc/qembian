// SPDX-License-Identifier: GPL-2.0-or-later
// Private inherited datagram socket. No audio files, listening sockets or network.
#import <AVFoundation/AVFoundation.h>
#import <AudioToolbox/AudioToolbox.h>
#include <poll.h>
#include <sys/socket.h>
#include <unistd.h>

enum { Frames = 480 };
typedef struct {
    int fd;
    unsigned used;
    int16_t block[Frames];
} Input;

static void receive(void *context, AudioQueueRef queue, AudioQueueBufferRef buffer,
                    const AudioTimeStamp *stamp, UInt32 count,
                    const AudioStreamPacketDescription *packets) {
    Input *state = context;
    const int16_t *src = buffer->mAudioData;
    for (unsigned i = 0; i < buffer->mAudioDataByteSize / 2; ++i) {
        state->block[state->used++] = src[i];
        if (state->used == Frames) {
            send(state->fd, state->block, sizeof(state->block), MSG_DONTWAIT);
            state->used = 0;
        }
    }
    AudioQueueEnqueueBuffer(queue, buffer, 0, NULL);
}

static OSStatus start(Input *state, AudioQueueRef *queue) {
    AudioStreamBasicDescription fmt = {
        .mSampleRate = 48000, .mFormatID = kAudioFormatLinearPCM,
        .mFormatFlags = kLinearPCMFormatFlagIsSignedInteger | kLinearPCMFormatFlagIsPacked,
        .mBytesPerPacket = 2, .mFramesPerPacket = 1, .mBytesPerFrame = 2,
        .mChannelsPerFrame = 1, .mBitsPerChannel = 16
    };
    state->used = 0;
    OSStatus status = AudioQueueNewInput(&fmt, receive, state, NULL, NULL, 0, queue);
    for (int i = 0; i < 4 && !status; i++) {
        AudioQueueBufferRef buf;
        status = AudioQueueAllocateBuffer(*queue, sizeof(state->block), &buf);
        if (!status) status = AudioQueueEnqueueBuffer(*queue, buf, 0, NULL);
    }
    return status ?: AudioQueueStart(*queue, NULL);
}

int main(int argc, char **argv) {
    @autoreleasepool {
        if (argc != 3 || (strcmp(argv[1],"--tone") && strcmp(argv[1],"--microphone"))) return 2;
        BOOL tone = !strcmp(argv[1],"--tone");
        Input input = { .fd = atoi(argv[2]) };
        if (input.fd < 3) return 2;
        if (!tone) {
            if ([AVCaptureDevice authorizationStatusForMediaType:AVMediaTypeAudio] == AVAuthorizationStatusNotDetermined) {
                dispatch_semaphore_t done = dispatch_semaphore_create(0);
                [AVCaptureDevice requestAccessForMediaType:AVMediaTypeAudio completionHandler:^(BOOL granted) {
                    dispatch_semaphore_signal(done);
                }];
                dispatch_semaphore_wait(done, DISPATCH_TIME_FOREVER);
            }
            if ([AVCaptureDevice authorizationStatusForMediaType:AVMediaTypeAudio] != AVAuthorizationStatusAuthorized) {
                fprintf(stderr,"Allow microphone access in System Settings > Privacy & Security > Microphone.\n");
                return 3;
            }
        }
        if (send(input.fd,"ready",5,0) != 5) return 4;
        AudioQueueRef queue = NULL;
        struct pollfd p = { .fd = input.fd, .events = POLLIN };
        pid_t parent = getppid();
        while (parent != 1 && getppid() == parent) {
            int rc = poll(&p, 1, 500);
            if (rc < 0 && errno == EINTR) continue;
            if (rc < 0 || p.revents & (POLLERR | POLLHUP | POLLNVAL)) break;
            if (!rc) {
                if (queue) {
                    AudioQueueStop(queue, true);
                    AudioQueueDispose(queue, true);
                    queue = NULL;
                    fprintf(stderr,"X6 microphone stopped\n");
                }
                continue;
            }
            char cmd;
            if (recv(input.fd,&cmd,1,0) != 1 || cmd != 'R') break;
            if (tone) {
                for (int i=0; i<Frames; i++)
                    input.block[i] = (int16_t)(4096 * sin((2 * M_PI * 9 / 480) * i));
                send(input.fd,input.block,sizeof(input.block),MSG_DONTWAIT);
            } else if (!queue) {
                OSStatus status = start(&input,&queue);
                if (status) {
                    fprintf(stderr,"Cannot open Mac microphone (%d)\n",(int)status);
                    if (queue) AudioQueueDispose(queue,true);
                    return 5;
                }
                fprintf(stderr,"X6 microphone active\n");
            }
        }
        if (queue) AudioQueueDispose(queue,true);
    }
    return 0;
}
