/**
 * Pure TypeScript Thai PromptPay EMVCo QR Code payload generator (CRC16-CCITT).
 * Supports 10-digit Thai mobile numbers (08x-xxx-xxxx) and 13-digit National/Tax IDs.
 */

function tlv(id: string, value: string): string {
  const len = String(value.length).padStart(2, "0");
  return `${id}${len}${value}`;
}

function crc16Ccitt(input: string): string {
  let crc = 0xffff;
  for (let i = 0; i < input.length; i++) {
    crc ^= input.charCodeAt(i) << 8;
    for (let bit = 0; bit < 8; bit++) {
      if ((crc & 0x8000) !== 0) {
        crc = ((crc << 1) ^ 0x1021) & 0xffff;
      } else {
        crc = (crc << 1) & 0xffff;
      }
    }
  }
  return crc.toString(16).toUpperCase().padStart(4, "0");
}

function formatTarget(promptpayId: string): { subTag: string; value: string } {
  const digits = promptpayId.replace(/\D/g, "");
  if (digits.length >= 13) {
    return { subTag: "02", value: digits.slice(0, 13) };
  }
  // Thai mobile number -> 0066 + 9 digits without leading 0
  const normalized = digits.startsWith("0") ? `0066${digits.slice(1)}` : digits;
  return { subTag: "01", value: normalized.padStart(13, "0") };
}

export function generatePromptPayPayload(promptpayId: string, amountThb?: number): string {
  const target = formatTarget(promptpayId);
  const merchantInfo = tlv("00", "A000000677010111") + tlv(target.subTag, target.value);

  const parts = [
    tlv("00", "01"),                         // Payload Format Indicator
    tlv("01", amountThb ? "12" : "11"),      // 12 = Dynamic (with exact amount), 11 = Static
    tlv("29", merchantInfo),                 // PromptPay Merchant Account Info
    tlv("53", "764"),                        // Currency: THB (764)
    tlv("58", "TH"),                         // Country Code: TH
  ];

  if (amountThb && amountThb > 0) {
    parts.splice(4, 0, tlv("54", amountThb.toFixed(2)));
  }

  const raw = parts.join("") + "6304";
  return raw + crc16Ccitt(raw);
}
