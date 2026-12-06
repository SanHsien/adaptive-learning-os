import { MAX_MATERIAL_CHARS, validateMaterial } from './core.js';
import { recognizeImage } from './ocr.js';
import { openBoundedDocx } from './docx-zip.js';

const MAX_OCR_PAGES = 20;

async function recognizePdfPage(page, signal) {
  signal?.throwIfAborted();
  const viewport = page.getViewport({scale: Math.min(1.5, 2200 / Math.max(page.view[2] - page.view[0], page.view[3] - page.view[1]))});
  const canvas = document.createElement('canvas');
  let blob;
  try {
    canvas.width = Math.ceil(viewport.width);
    canvas.height = Math.ceil(viewport.height);
    const context = canvas.getContext('2d', {alpha: false});
    if (!context) throw new Error('PDF OCR 畫布初始化失敗');
    context.fillStyle = '#ffffff';
    context.fillRect(0, 0, canvas.width, canvas.height);
    const render = page.render({canvasContext: context, viewport});
    const onAbort = () => render.cancel();
    signal?.addEventListener('abort', onAbort, {once: true});
    try {
      if (signal?.aborted) render.cancel();
      await render.promise;
    } catch (error) {
      signal?.throwIfAborted();
      throw error;
    } finally {
      signal?.removeEventListener('abort', onAbort);
    }
    signal?.throwIfAborted();
    blob = await new Promise((resolve, reject) => canvas.toBlob(value => value ? resolve(value) : reject(new Error('PDF 頁面影像產生失敗')), 'image/png'));
    signal?.throwIfAborted();
  } finally {
    canvas.width = 0;
    canvas.height = 0;
  }
  return recognizeImage(blob, signal);
}

const FORMATS = {
  txt: 'text/plain', md: 'text/markdown', markdown: 'text/markdown', csv: 'text/csv',
  srt: 'application/x-subrip', vtt: 'text/vtt',
  pdf: 'application/pdf',
  docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
};

const IMAGE_TYPES = {png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', webp: 'image/webp'};
const MEDIA_TYPES = {mp3: 'audio/mpeg', wav: 'audio/wav', m4a: 'audio/mp4', mp4: 'video/mp4', webm: 'video/webm'};

// Extract plain subtitle text without generating HTML or retaining angle brackets.
function subtitlePlainText(line) {
  const parts = line.split(/([<>])/);
  return parts.filter((part, index) => {
    if (part === '<' || part === '>') return false;
    // Only a complete, non-nested tag is discarded; incomplete text is kept.
    return !(parts[index - 1] === '<' && parts[index + 1] === '>');
  }).join('').trim();
}

export function parseSubtitle(text, extension) {
  if (typeof text !== 'string' || !['srt', 'vtt'].includes(extension)) throw new Error('逐字稿格式無效');
  const raw = text.replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n').trim();
  if (extension === 'vtt' && !/^WEBVTT(?:[ \t].*)?(?:\n|$)/.test(raw)) throw new Error('WebVTT 缺少 WEBVTT 標頭');
  const blocks = (extension === 'vtt' ? raw.replace(/^WEBVTT[^\n]*\n/, '').trim() : raw).split(/\n\s*\n/);
  const output = [];
  const timing = /^(?:\d{2}:)?\d{2}:\d{2}[,.]\d{3}\s+-->\s+(?:\d{2}:)?\d{2}:\d{2}[,.]\d{3}(?:\s+.*)?$/;
  for (const block of blocks) {
    const lines = block.split('\n').map(line => line.trim()).filter(Boolean);
    if (!lines.length || (extension === 'vtt' && /^(NOTE|STYLE|REGION)(?:\s|$)/.test(lines[0]))) continue;
    let index = lines.findIndex(line => timing.test(line));
    if (index < 0 || index > 1 || !lines.slice(index + 1).length) throw new Error('逐字稿時間碼或字幕內容無效');
    const words = lines.slice(index + 1).map(subtitlePlainText).filter(Boolean);
    if (!words.length) throw new Error('逐字稿字幕內容不可為空');
    output.push(words.join(' '));
  }
  if (!output.length) throw new Error('逐字稿未包含有效字幕');
  return output.join('\n');
}

export async function validateMediaFile(file) {
  const extension = file?.name?.toLowerCase().split('.').pop();
  const type = Object.hasOwn(MEDIA_TYPES, extension) ? MEDIA_TYPES[extension] : null;
  if (!type) throw new Error('影音僅支援 MP3、WAV、M4A、MP4、WebM');
  if (!file.size || file.size > 100 * 1024 * 1024) throw new Error('影音檔案上限為 100 MB，空檔不可匯入');
  const bytes = new Uint8Array(await file.slice(0, 32).arrayBuffer());
  const ascii = (start, end) => String.fromCharCode(...bytes.slice(start, end));
  const valid = extension === 'mp3' ? ascii(0, 3) === 'ID3' || (bytes[0] === 255 && (bytes[1] & 224) === 224)
    : extension === 'wav' ? ascii(0, 4) === 'RIFF' && ascii(8, 12) === 'WAVE'
    : extension === 'm4a' || extension === 'mp4' ? ascii(4, 8) === 'ftyp'
    : bytes[0] === 0x1a && bytes[1] === 0x45 && bytes[2] === 0xdf && bytes[3] === 0xa3;
  if (!valid) throw new Error('影音格式與檔案內容不符');
  return {name: file.name.slice(0, 180), type};
}

export async function validateImageFile(file) {
  const extension = file?.name?.toLowerCase().split('.').pop();
  const type = Object.hasOwn(IMAGE_TYPES, extension) ? IMAGE_TYPES[extension] : null;
  if (!type) throw new Error('圖片僅支援 PNG、JPEG、WebP');
  if (!file.size || file.size > 8 * 1024 * 1024) throw new Error('圖片檔案上限為 8 MB，空檔不可匯入');
  const bytes = new Uint8Array(await file.slice(0, 16).arrayBuffer());
  const valid = type === 'image/png'
    ? [137, 80, 78, 71, 13, 10, 26, 10].every((value, index) => bytes[index] === value)
    : type === 'image/jpeg'
      ? bytes[0] === 255 && bytes[1] === 216 && bytes[2] === 255
      : String.fromCharCode(...bytes.slice(0, 4)) === 'RIFF' && String.fromCharCode(...bytes.slice(8, 12)) === 'WEBP';
  if (!valid) throw new Error('圖片格式與檔案內容不符，請選擇有效圖片');
  return {name: file.name.slice(0, 180), type};
}

export async function parseMaterialFile(file, signal) {
  signal?.throwIfAborted();
  if (!file || typeof file.name !== 'string') throw new Error('請選擇教材檔案');
  const extension = file.name.toLowerCase().split('.').pop();
  const type = Object.hasOwn(FORMATS, extension) ? FORMATS[extension] : null;
  if (!type) throw new Error('支援 TXT、Markdown、CSV、SRT、VTT、PDF 或 DOCX；舊版 DOC 請先轉成 DOCX');
  if (!file.size || file.size > (['pdf', 'docx'].includes(extension) ? 8 : 1) * 1024 * 1024) {
    throw new Error('文字教材上限 1 MB，PDF／DOCX 上限 8 MB，空白檔案不可匯入');
  }
  let content;
  if (['txt', 'md', 'markdown', 'csv', 'srt', 'vtt'].includes(extension)) {
    content = (await file.text()).replace(/^\uFEFF/, '');
    if (['srt', 'vtt'].includes(extension)) content = parseSubtitle(content, extension);
  } else if (extension === 'pdf') {
    const pdfjs = await import('../vendor/pdf.min.mjs');
    pdfjs.GlobalWorkerOptions.workerSrc = new URL('../vendor/pdf.worker.min.mjs', import.meta.url).href;
    const task = pdfjs.getDocument({data: new Uint8Array(await file.arrayBuffer()), isEvalSupported: false, maxImageSize: 16000000, canvasMaxAreaInBytes: 64000000});
    let pdf;
    try {
      pdf = await task.promise;
      if (pdf.numPages > 100) throw new Error('PDF 超過 100 頁上限，請先拆分教材');
      const pages = [];
      let charCount = 0;
      let ocrPages = 0;
      for (let index = 1; index <= pdf.numPages; index++) {
        signal?.throwIfAborted();
        const page = await pdf.getPage(index);
        let text;
        try {
          const reader = page.streamTextContent().getReader();
          const lines = [];
          let length = charCount;
          const onAbort = () => { void reader.cancel(new Error("PDF extraction aborted")).catch(() => {}); };
          signal?.addEventListener('abort', onAbort, {once: true});
          try {
            while (true) {
              signal?.throwIfAborted();
              const {done, value} = await reader.read();
              signal?.throwIfAborted();
              if (done) break;
              for (const item of value.items) {
                if (!item.str) continue;
                length += item.str.length + 1;
                if (length > MAX_MATERIAL_CHARS) throw new Error('擷取文字超過十萬字元，請先拆分教材');
                lines.push(item.str);
              }
            }
          } finally {
            signal?.removeEventListener('abort', onAbort);
            void reader.cancel(new Error("PDF text extraction finished")).catch(() => {});
          }
          text = lines.join(' ').trim();
          if (!text) {
            if (++ocrPages > MAX_OCR_PAGES) throw new Error('掃描 PDF OCR 上限為 20 頁，請拆分教材');
            try { text = await recognizePdfPage(page, signal); }
            catch (error) {
              signal?.throwIfAborted();
              throw new Error(`第 ${index} 頁 OCR 失敗：${error.message}`);
            }
          }
        } finally {
          page.cleanup();
        }
        const pageText = `【第 ${index} 頁】\n${text}`;
        charCount += pageText.length;
        if (charCount > MAX_MATERIAL_CHARS) throw new Error('擷取文字超過十萬字元，請先拆分教材');
        pages.push(pageText);
      }
      content = pages.join('\n\n');
    } finally { await task.destroy(); }
  } else {
    if (!globalThis.mammoth?.extractRawText) throw new Error('Word 解析元件尚未載入');
    const archive = await openBoundedDocx(await file.arrayBuffer(), signal);
    const result = await globalThis.mammoth.extractRawText({arrayBuffer: archive});
    content = result.value;
  }
  signal?.throwIfAborted();
  if (!content.trim() || (extension === 'pdf' && !content.replace(/【第 \d+ 頁】/g, '').trim())) throw new Error('未擷取到文字；掃描型 PDF／圖片須先 OCR，原教材未變更');
  validateMaterial(content);
  return {content, source: {name: file.name.slice(0, 180), type}};
}
