/**
 * Email Worker - Receives emails from Cloudflare Email Routing
 */

import { EmailMessage } from 'cloudflare:email';

const VERIFICATION_PATTERNS = [
  /\b(\d{6})\b/g,
  /\b(\d{4})\b/g,
  /(?:verification|verify|confirm|code|pin|otp|验证码)[\s:：]*([A-Za-z0-9]{4,8})/gi,
  /([A-Za-z0-9]{4,8})[\s]*(?:is your|as your)/gi,
];

function extractVerificationCodes(content) {
  if (!content) return [];
  const codes = new Set();
  for (const pattern of VERIFICATION_PATTERNS) {
    const matches = content.matchAll(pattern);
    for (const match of matches) {
      const code = match[1];
      if (code && code.length >= 4 && code.length <= 8) {
        const year = parseInt(code);
        if (year >= 1900 && year <= 2100) continue;
        if (/^(\d)\1+$/.test(code)) continue;
        codes.add(code);
      }
    }
  }
  return Array.from(codes);
}

function extractEmailAddress(header) {
  if (!header) return '';
  const match = header.match(/<([^>]+)>/);
  if (match) return match[1].toLowerCase();
  const emailMatch = header.match(/[\w.-]+@[\w.-]+\.\w+/);
  return emailMatch ? emailMatch[0].toLowerCase() : header.toLowerCase();
}

export default {
  async email(message, env, ctx) {
    // Use message.to and message.from directly
    const toEmail = (message.to || '').toLowerCase();
    const fromEmail = (message.from || '').toLowerCase();
    const subject = message.headers.get('subject') || '';

    const [prefix, domain] = toEmail.split('@');

    console.log(`📧 From: ${fromEmail}`);
    console.log(`📬 To: ${toEmail}`);
    console.log(`📝 Subject: ${subject}`);

    // Get raw email content
    let rawContent = '';
    let textContent = '';
    let htmlContent = '';

    try {
      // message.raw is a ReadableStream
      const reader = message.raw.getReader();
      const chunks = [];
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        chunks.push(value);
      }
      // Combine chunks
      const totalLength = chunks.reduce((acc, chunk) => acc + chunk.length, 0);
      const combined = new Uint8Array(totalLength);
      let offset = 0;
      for (const chunk of chunks) {
        combined.set(chunk, offset);
        offset += chunk.length;
      }
      rawContent = new TextDecoder().decode(combined);
      console.log(`📦 Raw length: ${rawContent.length}`);
    } catch (e) {
      console.log(`⚠️ Raw error: ${e.message || e}`);
    }

    // Extract verification code from raw content
    const codes = extractVerificationCodes(rawContent);
    const verificationCode = codes[0] || null;

    console.log(`🔢 Codes found: ${codes.join(', ') || 'none'}`);

    // Store in D1
    try {
      await env.DB.prepare(`
        INSERT INTO emails (email, prefix, domain, sender, subject, verification_code, raw_content)
        VALUES (?, ?, ?, ?, ?, ?, ?)
      `).bind(toEmail, prefix, domain, fromEmail, subject, verificationCode, rawContent.substring(0, 10000)).run();
      console.log(`✅ Stored`);
    } catch (e) {
      console.log(`❌ DB error: ${e.message || e}`);
    }
  },
};
