#include "Water_OTA.h"
#include "Net_Config.h"
#include <time.h>
#include <ArduinoJson.h>
#include <Update.h>
#include <esp_ota_ops.h>
#include <mbedtls/md.h>
#include <mbedtls/sha256.h>
#include <array>
#include <cstring>

namespace
{
  PubSubClient *otaMqtt = nullptr;

  String waterOtaKey()
  {
    Preferences store;
    if (!store.begin("waterOta", true)) return {};
    return store.getString("key", "");
  }

  // Keep the last accepted expiry across reboots, including without a valid RTC.
  bool acceptExpiry(uint32_t expiry)
  {
    const auto now = time(nullptr);
    if (!expiry || (now > 1700000000 && expiry <= now)) return false;
    Preferences store;
    if (!store.begin("waterOta", false)) return false;
    return expiry > store.getULong("lastExpiry", 0)
        && store.putULong("lastExpiry", expiry) == sizeof(uint32_t);
  }

  constexpr size_t OTA_HEADER_SIZE = 18;
  constexpr uint32_t OTA_MAX_SIZE = 0x140000;

  struct WaterOtaState
  {
    bool active = false;
    uint32_t lastChunkMs = 0;
    String commandId;
    String version;
    String expectedHash;
    String transferId;
    uint32_t size = 0;
    uint16_t chunkCount = 0;
    uint16_t nextChunk = 0;
    uint16_t chunkSize = 0;
    mbedtls_sha256_context sha;
  };

  WaterOtaState &otaState()
  {
    static WaterOtaState state;
    return state;
  }

  bool isHex(const String &value, size_t expectedLength)
  {
    if (value.length() != expectedLength)
      return false;
    for (size_t i = 0; i < expectedLength; ++i)
      if (!isxdigit(value[i]))
        return false;
    return true;
  }

  bool verifyManifest(const JsonObjectConst &envelope, const JsonObjectConst &payload)
  {
    const auto key = waterOtaKey();
    if (key.length() != 64)
      return false;
    String canonical = "aitogy-rover-ota-v1\n" + getDeviceId() + "\n";
    canonical += String(envelope["command_id"].as<const char *>()) + "\n";
    canonical += String(envelope["expires_at"].as<long long>()) + "\n";
    canonical += String(payload["version"].as<const char *>()) + "\n";
    canonical += String(payload["size"].as<uint32_t>()) + "\n";
    auto digest = String(payload["sha256"].as<const char *>());
    auto transfer = String(payload["transfer_id"].as<const char *>());
    digest.toLowerCase();
    transfer.toLowerCase();
    canonical += digest + "\n" + transfer + "\n";
    canonical += String(payload["chunk_size"].as<uint16_t>()) + "\n";
    canonical += String(payload["chunk_count"].as<uint16_t>());

    std::array<uint8_t,32> signature = {};

    if (
      const auto *info = mbedtls_md_info_from_type(MBEDTLS_MD_SHA256);
      !info || mbedtls_md_hmac(info, reinterpret_cast<const uint8_t *>(key.c_str()), key.length(),
      reinterpret_cast<const uint8_t *>(canonical.c_str()), canonical.length(), signature.data()) != 0
    )
      return false;
    std::array<char,65> signatureHex = {};
    for (size_t i = 0; i < sizeof(signature); ++i)
      snprintf(signatureHex.data() + i * 2, 3, "%02x", signature[i]);
    auto supplied = String(payload["ota_signature"].as<const char *>());
    supplied.toLowerCase();
    return supplied.length() == 64 && supplied == signatureHex.data();
  }

  void reportResult(bool ok, const String &error)
  {
    const auto &state = otaState();
    StaticJsonDocument<384> result;
    result["type"] = "result";
    result["command_id"] = state.commandId;
    auto payload = result.createNestedObject("payload");
    payload["ok"] = ok;
    payload["version"] = state.version;
    if (!error.isEmpty())
      payload["error"] = error;
    String serialized;
    serializeJson(result, serialized);
    const auto topic = String("pi/devices/") + getDeviceId() + "/events";
    otaMqtt->publish(topic.c_str(), reinterpret_cast<const uint8_t *>(serialized.c_str()), serialized.length(), false);
  }

  void abortTransfer(const String &reason)
  {
    auto &state = otaState();
    if (state.active)
      Update.abort();
    state.active = false;
    mbedtls_sha256_free(&state.sha);
    reportResult(false, reason);
    Serial.printf("[WATER OTA] Update aborted: %s\n", reason.c_str());
  }

  bool acceptManifest(const uint8_t *data, size_t length)
  {
    StaticJsonDocument<1024> doc;
    if (deserializeJson(doc, data, length) != DeserializationError::Ok || !doc.is<JsonObject>())
      return false;
    JsonObjectConst envelope = doc.as<JsonObjectConst>();
    if (envelope["type"] != "command" || envelope["command_type"] != "water_level.ota.install")
      return false;
    JsonObjectConst payload = envelope["payload"].as<JsonObjectConst>();
    const auto target = payload["target"] | "";
    const uint32_t size = payload["size"] | 0U;
    const uint16_t chunkSize = payload["chunk_size"] | uint16_t{0};
    const uint16_t chunks = payload["chunk_count"] | uint16_t{0};
    const auto version = String(payload["version"] | "");
    const auto hash = String(payload["sha256"] | "");
    const auto transfer = String(payload["transfer_id"] | "");
    if (target != "ESP32_WATER_LEVEL" || size == 0 || size > OTA_MAX_SIZE || chunkSize != 4096 ||
        chunks == 0 || chunks != (size + chunkSize - 1) / chunkSize || !isHex(hash, 64) || !isHex(transfer, 16) ||
        envelope["device_id"] != getDeviceId() || !verifyManifest(envelope, payload)
        || !acceptExpiry(envelope["expires_at"] | 0U))
    {
      Serial.println("[WATER OTA] Invalid, expired or unauthenticated manifest");
      return true;
    }

    auto &state = otaState();
    if (state.active) abortTransfer("superseded by a newer transfer");
    state.commandId = envelope["command_id"] | "";
    state.version = version;
    state.expectedHash = hash;
    state.transferId = transfer;
    state.size = size;
    state.chunkCount = chunks;
    state.chunkSize = chunkSize;
    state.nextChunk = 0;
    if (!Update.begin(size, U_FLASH))
    {
      reportResult(false, "could not open OTA partition");
      return true;
    }
    mbedtls_sha256_init(&state.sha);
    if (mbedtls_sha256_starts_ret(&state.sha, 0) != 0)
    {
      Update.abort();
      reportResult(false, "could not initialize SHA-256");
      return true;
    }
    state.lastChunkMs = millis();
    state.active = true;
    Serial.printf("[WATER OTA] Receiving %s (%u bytes, %u MQTT chunks)\n",
                  state.version.c_str(), static_cast<unsigned>(size), static_cast<unsigned>(chunks));
    return true;
  }

  size_t writeOtaPayload(const uint8_t *data, size_t length)
  {
    std::array<uint8_t, 512> buffer;
    size_t written = 0;
    while (written < length)
    {
      const size_t remaining = length - written;
      const size_t chunkLength = remaining < buffer.size() ? remaining : buffer.size();
      memcpy(buffer.data(), data + written, chunkLength);
      const size_t chunkWritten = Update.write(buffer.data(), chunkLength);
      written += chunkWritten;
      if (chunkWritten != chunkLength)
        return written;
    }
    return written;
  }

  bool acceptChunk(const uint8_t *data, size_t length)
  {
    auto &state = otaState();
    if (length < OTA_HEADER_SIZE || memcmp(data, "ROTA", 4) != 0)
      return false;
    if (!state.active)
      return true;
    const auto index = static_cast<uint16_t>(data[12] * 256 | data[13]);
    const auto count = static_cast<uint16_t>(data[14] * 256 | data[15]);
    const auto payloadLength = static_cast<uint16_t>(data[16] *256 | data[17]);
    const auto *transferBytes = data + 4;
    std::array<uint8_t, 8> expectedTransfer = {};
    for (size_t i = 0; i < 8; ++i)
      expectedTransfer[i] = static_cast<uint8_t>(strtoul(state.transferId.substring(i * 2, i * 2 + 2).c_str(), nullptr, 16));
    if (memcmp(transferBytes, expectedTransfer.data(), expectedTransfer.size()) != 0 || index < state.nextChunk)
      return true;
    if (count != state.chunkCount || index != state.nextChunk || payloadLength == 0 || length != OTA_HEADER_SIZE + payloadLength)
    {
      abortTransfer("invalid or out-of-order firmware chunk");
      return true;
    }

    if (const uint32_t expectedLength = index + 1 < count ? state.chunkSize : state.size - static_cast<uint32_t>(index) * state.chunkSize;
      payloadLength != expectedLength || writeOtaPayload(data + OTA_HEADER_SIZE, payloadLength) != payloadLength ||
        mbedtls_sha256_update_ret(&state.sha, data + OTA_HEADER_SIZE, payloadLength) != 0)
    {
      abortTransfer("firmware write failed");
      return true;
    }
    state.lastChunkMs = millis();
    ++state.nextChunk;
    if (state.nextChunk != state.chunkCount)
      return true;

    std::array<uint8_t, 32> digest = {};
    if (mbedtls_sha256_finish_ret(&state.sha, digest.data()) != 0)
    {
      abortTransfer("SHA-256 finalization failed");
      return true;
    }
    std::array<char, 65> digestHex = {};
    for (size_t i = 0; i < digest.size(); ++i)
      snprintf(digestHex.data() + i * 2, 3, "%02x", digest[i]);
    auto expectedHash = state.expectedHash;
    expectedHash.toLowerCase();
    if (expectedHash != digestHex.data() || !Update.end(true) || !Update.isFinished())
    {
      abortTransfer("firmware SHA-256 mismatch or invalid ESP32 image");
      return true;
    }
    state.active = false;
    mbedtls_sha256_free(&state.sha);
    reportResult(true, "firmware verified and installed; rebooting");
    Serial.println("[WATER OTA] Firmware verified; rebooting.");
    delay(500);
    ESP.restart();
    return true;
  }
}

void handleWaterOta(PubSubClient &mqtt, const uint8_t *payload, size_t length)
{
  otaMqtt = &mqtt;
  if (length >= 4 && memcmp(payload, "ROTA", 4) == 0)
    acceptChunk(payload, length);
  else
    acceptManifest(payload, length);
}

bool waterOtaReady()
{
  return isHex(waterOtaKey(), 64) && esp_ota_get_next_update_partition(nullptr);
}

bool setWaterOtaKey(const String &key)
{
  if (!isHex(key, 64)) return false;
  Preferences store;
  if (!store.begin("waterOta", false)) return false;
  if (store.getString("key", "") == key) return true;
  const bool saved = store.putString("key", key) == 64;
  if (saved) store.remove("lastExpiry");
  return saved;
}

void serviceWaterOta()
{
  const auto &state = otaState();
  if (state.active && millis() - state.lastChunkMs > 45000UL)
    abortTransfer("firmware transfer timed out");
}
