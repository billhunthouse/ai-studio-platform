/** 疑似凭据检测（批次 3）：发送前本地检测，宁可提示勿漏判明显凭据、勿误伤普通文本 */

const PATTERNS: RegExp[] = [
  /(?:password|passwd|pwd|secret|token|api[_-]?key|private[_-]?key|access[_-]?key)\s*[:=]\s*\S{4,}/i,
  /-----BEGIN [A-Z ]*PRIVATE KEY-----/,
  /\b(?:sk|ak|pk|xox[bap])-[A-Za-z0-9_-]{10,}\b/,
  /Bearer\s+[A-Za-z0-9._-]{12,}/i,
];

/** 返回命中的凭据模式是否存在（true = 疑似凭据） */
export function looksLikeCredential(text: string): boolean {
  return PATTERNS.some((p) => p.test(text));
}
