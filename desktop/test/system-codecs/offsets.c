#include <libavcodec/avcodec.h>
#include <libavutil/opt.h>
#include <libavutil/frame.h>
#include <stddef.h>
#include <stdio.h>
#define P(s,f) printf(#s"."#f"=%zu ",offsetof(s,f))
int main(){printf("codec %d util %d | ",LIBAVCODEC_VERSION_MAJOR,LIBAVUTIL_VERSION_MAJOR);
P(AVPacket,pts);P(AVPacket,dts);P(AVPacket,data);P(AVPacket,size);
P(AVFrame,data);P(AVFrame,linesize);P(AVFrame,extended_data);P(AVFrame,width);P(AVFrame,height);P(AVFrame,nb_samples);P(AVFrame,format);P(AVFrame,sample_aspect_ratio);P(AVFrame,pts);P(AVFrame,sample_rate);P(AVFrame,buf);P(AVFrame,color_range);P(AVFrame,color_primaries);P(AVFrame,color_trc);P(AVFrame,colorspace);
#if LIBAVUTIL_VERSION_INT >= AV_VERSION_INT(57,24,100)
P(AVFrame,ch_layout);printf("chl=%zu ",sizeof(AVChannelLayout));
#endif
#if LIBAVUTIL_VERSION_MAJOR < 59
P(AVFrame,channels);P(AVFrame,channel_layout);
#endif
P(AVCodec,name);P(AVOption,name);P(AVOption,offset);P(AVOption,type);P(AVOption,flags);
printf("AAC=%d H264=%d ver=%s\n",AV_CODEC_ID_AAC,AV_CODEC_ID_H264,av_version_info());return 0;}
