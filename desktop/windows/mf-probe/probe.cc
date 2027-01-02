// Asks Windows' own AAC and H.264 decoders what they do with our test clips.
// A development tool: it ships nowhere. It mirrors how the browser feeds them.
#include <windows.h>
#include <initguid.h>
#include <mfapi.h>
#include <mferror.h>
#include <mfidl.h>
#include <mftransform.h>
#include <mmreg.h>
#include <wmcodecdsp.h>
#include <wrl/client.h>
#include <cstdio>
#include <cstdint>
#include <string>
#include <vector>

using Microsoft::WRL::ComPtr;
using Bytes = std::vector<uint8_t>;

static Bytes Read(const char* path) {
  FILE* f = nullptr;
  fopen_s(&f, path, "rb");
  Bytes out;
  if (!f) return out;
  int c;
  while ((c = fgetc(f)) != EOF) out.push_back(static_cast<uint8_t>(c));
  fclose(f);
  return out;
}

static ComPtr<IMFSample> Sample(const uint8_t* data, size_t size, LONGLONG time, DWORD capacity = 0, DWORD align = 0) {
  ComPtr<IMFSample> sample;
  ComPtr<IMFMediaBuffer> buffer;
  MFCreateSample(&sample);
  MFCreateAlignedMemoryBuffer(capacity ? capacity : static_cast<DWORD>(size), align > 1 ? align - 1 : 0, &buffer);
  if (data) {
    BYTE* p = nullptr;
    buffer->Lock(&p, nullptr, nullptr);
    memcpy(p, data, size);
    buffer->Unlock();
    buffer->SetCurrentLength(static_cast<DWORD>(size));
    sample->SetSampleTime(time);
    sample->SetSampleDuration(1);
  }
  sample->AddBuffer(buffer.Get());
  return sample;
}

// ---- AAC ----
struct Aac {
  ComPtr<IMFTransform> mft;
  ComPtr<IMFSample> out;
  UINT32 channels = 0, rate = 0, want_channels = 0;
  long long frames = 0;

  bool SelectOutput() {
    ComPtr<IMFMediaType> chosen;
    for (DWORD i = 0;; ++i) {
      ComPtr<IMFMediaType> t;
      if (FAILED(mft->GetOutputAvailableType(0, i, &t))) break;
      GUID sub{};
      t->GetGUID(MF_MT_SUBTYPE, &sub);
      if (sub != MFAudioFormat_Float) continue;
      UINT32 c = 0, r = 0;
      t->GetUINT32(MF_MT_AUDIO_NUM_CHANNELS, &c);
      t->GetUINT32(MF_MT_AUDIO_SAMPLES_PER_SECOND, &r);
      printf("    offers %u ch %u Hz\n", c, r);
      if (!chosen && (c == want_channels || c == 2 * want_channels)) chosen = t;
    }
    if (!chosen || FAILED(mft->SetOutputType(0, chosen.Get(), 0))) return false;
    chosen->GetUINT32(MF_MT_AUDIO_NUM_CHANNELS, &channels);
    chosen->GetUINT32(MF_MT_AUDIO_SAMPLES_PER_SECOND, &rate);
    MFT_OUTPUT_STREAM_INFO info{};
    mft->GetOutputStreamInfo(0, &info);
    out = Sample(nullptr, 0, 0, info.cbSize, info.cbAlignment);
    printf("    chose %u ch %u Hz\n", channels, rate);
    return true;
  }

  long Pump() {
    long got = 0;
    for (;;) {
      ComPtr<IMFMediaBuffer> b;
      out->GetBufferByIndex(0, &b);
      b->SetCurrentLength(0);
      MFT_OUTPUT_DATA_BUFFER data{};
      data.pSample = out.Get();
      DWORD status = 0;
      HRESULT hr = mft->ProcessOutput(0, 1, &data, &status);
      if (data.pEvents) data.pEvents->Release();
      if (hr == MF_E_TRANSFORM_STREAM_CHANGE) {
        printf("    stream change\n");
        if (!SelectOutput()) return -1;
        continue;
      }
      if (hr == MF_E_TRANSFORM_NEED_MORE_INPUT) return got;
      if (FAILED(hr)) { printf("    ProcessOutput 0x%08lx\n", hr); return -1; }
      ComPtr<IMFMediaBuffer> result;
      out->ConvertToContiguousBuffer(&result);
      DWORD length = 0;
      result->GetCurrentLength(&length);
      got += length / 4 / channels;
    }
  }
};

static void RunAac(const char* path) {
  static const int kRates[] = {96000, 88200, 64000, 48000, 44100, 32000, 24000, 22050, 16000, 12000, 11025, 8000, 7350};
  Bytes file = Read(path);
  printf("AAC %s (%zu bytes)\n", path, file.size());
  if (file.size() < 7) return;
  const int object = (file[2] >> 6) + 1, index = (file[2] >> 2) & 15;
  const int config = ((file[2] & 1) << 2) | (file[3] >> 6);
  const int channels = config == 7 ? 8 : config;
  const int rate = kRates[index];

  Aac aac;
  aac.want_channels = channels;
  MFT_REGISTER_TYPE_INFO type{MFMediaType_Audio, MFAudioFormat_AAC};
  IMFActivate** acts = nullptr;
  UINT32 count = 0;
  HRESULT hr = MFTEnumEx(MFT_CATEGORY_AUDIO_DECODER, MFT_ENUM_FLAG_SYNCMFT | MFT_ENUM_FLAG_LOCALMFT | MFT_ENUM_FLAG_SORTANDFILTER, &type, nullptr, &acts, &count);
  if (FAILED(hr) || !count) { printf("  no AAC decoder: 0x%08lx, %u\n", hr, count); return; }
  acts[0]->ActivateObject(IID_PPV_ARGS(&aac.mft));
  for (UINT32 i = 0; i < count; ++i) acts[i]->Release();
  CoTaskMemFree(acts);

  Bytes wave(sizeof(HEAACWAVEINFO) + 2);
  auto* info = reinterpret_cast<HEAACWAVEINFO*>(wave.data());
  info->wfx.wFormatTag = WAVE_FORMAT_MPEG_HEAAC;
  info->wfx.nChannels = static_cast<WORD>(channels);
  info->wfx.nSamplesPerSec = rate;
  info->wfx.wBitsPerSample = 16;
  info->wfx.nBlockAlign = 1;
  info->wfx.nAvgBytesPerSec = rate * channels * 2;
  info->wfx.cbSize = static_cast<WORD>(wave.size() - sizeof(WAVEFORMATEX));
  info->wAudioProfileLevelIndication = 0xFE;
  wave[sizeof(HEAACWAVEINFO)] = static_cast<uint8_t>((2 << 3) | (index >> 1));
  wave[sizeof(HEAACWAVEINFO) + 1] = static_cast<uint8_t>(((index & 1) << 7) | (config << 3));

  ComPtr<IMFMediaType> input;
  MFCreateMediaType(&input);
  input->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Audio);
  input->SetGUID(MF_MT_SUBTYPE, MFAudioFormat_AAC);
  MFInitMediaTypeFromWaveFormatEx(input.Get(), &info->wfx, static_cast<UINT32>(wave.size()));
  hr = aac.mft->SetInputType(0, input.Get(), 0);
  printf("  header: object %d, %d ch, %d Hz; SetInputType 0x%08lx\n", object, channels, rate, hr);
  if (FAILED(hr) || !aac.SelectOutput()) { printf("  REFUSED\n"); return; }
  aac.mft->ProcessMessage(MFT_MESSAGE_NOTIFY_BEGIN_STREAMING, 0);

  int packets = 0;
  std::string first;
  for (size_t at = 0; at + 7 <= file.size();) {
    const size_t size = ((file[at + 3] & 3) << 11) | (file[at + 4] << 3) | (file[at + 5] >> 5);
    const size_t header = (file[at + 1] & 1) ? 7 : 9;
    if (size <= header || at + size > file.size()) break;
    auto sample = Sample(&file[at + header], size - header, packets * 1000);
    hr = aac.mft->ProcessInput(0, sample.Get(), 0);
    if (FAILED(hr)) { printf("  ProcessInput 0x%08lx at packet %d\n", hr, packets); return; }
    long got = aac.Pump();
    if (got < 0) return;
    if (packets < 4) first += std::to_string(got) + " ";
    aac.frames += got;
    at += size;
    ++packets;
  }
  const long long before = aac.frames;
  aac.mft->ProcessMessage(MFT_MESSAGE_COMMAND_DRAIN, 0);
  long tail = aac.Pump();
  printf("  RESULT %d packets, output after first inputs: %s; %lld frames before drain, %ld at drain; %u ch %u Hz\n",
         packets, first.c_str(), before, tail, aac.channels, aac.rate);
}

// ---- H.264 ----
struct Video {
  ComPtr<IMFTransform> mft;
  UINT32 width = 0, height = 0, out_size = 0, align = 0, stride = 0;
  int area_w = 0, area_h = 0, outputs = 0, first_output = -1;
  bool ordered = true, provides = false;
  LONGLONG last = -1;
  FILE* dump = nullptr;

  bool SelectOutput() {
    for (DWORD i = 0;; ++i) {
      ComPtr<IMFMediaType> t;
      if (FAILED(mft->GetOutputAvailableType(0, i, &t))) return false;
      GUID sub{};
      t->GetGUID(MF_MT_SUBTYPE, &sub);
      if (sub != MFVideoFormat_NV12) continue;
      if (FAILED(mft->SetOutputType(0, t.Get(), 0))) return false;
      MFGetAttributeSize(t.Get(), MF_MT_FRAME_SIZE, &width, &height);
      stride = MFGetAttributeUINT32(t.Get(), MF_MT_DEFAULT_STRIDE, width);
      MFVideoArea area{};
      area_w = width;
      area_h = height;
      if (SUCCEEDED(t->GetBlob(MF_MT_MINIMUM_DISPLAY_APERTURE, reinterpret_cast<UINT8*>(&area), sizeof(area), nullptr))) {
        area_w = area.Area.cx;
        area_h = area.Area.cy;
      }
      MFT_OUTPUT_STREAM_INFO info{};
      mft->GetOutputStreamInfo(0, &info);
      out_size = info.cbSize;
      align = info.cbAlignment;
      provides = info.dwFlags & MFT_OUTPUT_STREAM_PROVIDES_SAMPLES;
      printf("    output %ux%u, visible %dx%d, stride %d, size %u, provides samples %d\n", width, height, area_w, area_h, static_cast<int>(stride), out_size, provides);
      return true;
    }
  }

  bool Pump(int input_index) {
    for (;;) {
      ComPtr<IMFSample> sample;
      if (!provides) sample = Sample(nullptr, 0, 0, out_size ? out_size : 1, align);
      MFT_OUTPUT_DATA_BUFFER data{};
      data.pSample = sample.Get();
      DWORD status = 0;
      HRESULT hr = mft->ProcessOutput(0, 1, &data, &status);
      if (data.pEvents) data.pEvents->Release();
      if (hr == MF_E_TRANSFORM_STREAM_CHANGE) { if (!SelectOutput()) return false; continue; }
      if (hr == MF_E_TRANSFORM_NEED_MORE_INPUT) return true;
      if (FAILED(hr)) { printf("    ProcessOutput 0x%08lx\n", hr); return false; }
      LONGLONG time = 0;
      data.pSample->GetSampleTime(&time);
      if (time <= last) ordered = false;
      last = time;
      if (first_output < 0) first_output = input_index;
      ++outputs;
      ComPtr<IMFMediaBuffer> buffer;
      data.pSample->ConvertToContiguousBuffer(&buffer);
      BYTE* p = nullptr;
      DWORD length = 0;
      buffer->Lock(&p, nullptr, &length);
      if (dump && length >= stride * height * 3 / 2) {
        for (int y = 0; y < area_h; ++y) fwrite(p + y * stride, 1, area_w, dump);
        for (int y = 0; y < (area_h + 1) / 2; ++y) fwrite(p + stride * height + y * stride, 1, (area_w + 1) / 2 * 2, dump);
      }
      buffer->Unlock();
    }
  }
};

static void RunH264(const char* path, const char* dump_path) {
  Bytes file = Read(path);
  printf("H264 %s (%zu bytes)\n", path, file.size());
  std::vector<size_t> starts;
  for (size_t i = 0; i + 4 < file.size(); ++i)
    if (!file[i] && !file[i + 1] && !file[i + 2] && file[i + 3] == 1 && (file[i + 4] & 31) == 9) starts.push_back(i);
  starts.push_back(file.size());

  Video video;
  HRESULT hr = CoCreateInstance(CLSID_CMSH264DecoderMFT, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&video.mft));
  if (FAILED(hr)) { printf("  no H.264 decoder: 0x%08lx\n", hr); return; }
  ComPtr<IMFMediaType> input;
  MFCreateMediaType(&input);
  input->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Video);
  input->SetGUID(MF_MT_SUBTYPE, MFVideoFormat_H264);
  hr = video.mft->SetInputType(0, input.Get(), 0);
  printf("  SetInputType 0x%08lx\n", hr);
  if (FAILED(hr) || !video.SelectOutput()) { printf("  REFUSED\n"); return; }
  video.mft->ProcessMessage(MFT_MESSAGE_NOTIFY_BEGIN_STREAMING, 0);
  if (dump_path) fopen_s(&video.dump, dump_path, "wb");

  int units = static_cast<int>(starts.size()) - 1;
  for (int i = 0; i < units; ++i) {
    auto sample = Sample(&file[starts[i]], starts[i + 1] - starts[i], i * 333333LL);
    hr = video.mft->ProcessInput(0, sample.Get(), 0);
    if (FAILED(hr)) { printf("  ProcessInput 0x%08lx at %d\n", hr, i); break; }
    if (!video.Pump(i)) break;
  }
  video.mft->ProcessMessage(MFT_MESSAGE_COMMAND_DRAIN, 0);
  video.Pump(units);
  if (video.dump) fclose(video.dump);
  printf("  RESULT %d units in, %d pictures out, first after input %d, times in order %d, %dx%d\n",
         units, video.outputs, video.first_output, video.ordered, video.area_w, video.area_h);
}

int main(int argc, char** argv) {
  CoInitializeEx(nullptr, COINIT_MULTITHREADED);
  HRESULT hr = MFStartup(MF_VERSION, MFSTARTUP_LITE);
  printf("MFStartup 0x%08lx\n", hr);
  if (FAILED(hr) || argc < 2) return 1;
  const std::string path = argv[1];
  if (path.size() > 4 && path.substr(path.size() - 4) == ".aac") RunAac(argv[1]);
  else RunH264(argv[1], argc > 2 ? argv[2] : nullptr);
  fflush(stdout);
  return 0;
}
