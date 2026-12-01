import test from 'node:test';
import assert from 'node:assert/strict';
import {checkImageDimensions, recognizeImage} from '../src/ocr.js';

test('OCR 僅接受可控的影像大小並縮至 2200 邊長', () => {
  assert.equal(checkImageDimensions(1000, 1000), 1);
  assert.equal(checkImageDimensions(4400, 2200), 0.5);
  assert.throws(() => checkImageDimensions(5000, 5000), /2,000 萬/);
  assert.throws(() => checkImageDimensions(0, 1), /2,000 萬/);
  assert.throws(() => checkImageDimensions(NaN, 2), /2,000 萬/);
});

test('OCR 取消時會停止 Worker，且不可回傳已取消結果', async () => {
  const previous = {
    createImageBitmap: globalThis.createImageBitmap,
    document: globalThis.document,
    Tesseract: globalThis.Tesseract
  };
  let started;
  const startedPromise = new Promise(resolve => { started = resolve; });
  let terminated = 0;
  globalThis.createImageBitmap = async () => ({width: 100, height: 100, close() {}});
  globalThis.document = {
    createElement: () => ({
      width: 0, height: 0,
      getContext: () => ({fillRect() {}, drawImage() {}}),
      toBlob: callback => callback(new Blob(['image']))
    })
  };
  globalThis.Tesseract = {
    createWorker: async () => ({
      recognize: () => { started(); return new Promise(() => {}); },
      terminate: async () => { terminated++; }
    })
  };
  try {
    const controller = new AbortController();
    const promise = recognizeImage(new Blob(['image']), controller.signal);
    await startedPromise;
    controller.abort();
    await assert.rejects(promise, {name: 'AbortError'});
    assert.equal(terminated, 1);
  } finally {
    for (const [key, value] of Object.entries(previous)) {
      if (value === undefined) delete globalThis[key];
      else globalThis[key] = value;
    }
  }
});

test('Worker 尚在初始化時取消，初始化完成後仍應終止且不執行辨識', async () => {
  const previous = {
    createImageBitmap: globalThis.createImageBitmap,
    document: globalThis.document,
    Tesseract: globalThis.Tesseract
  };
  let finishInitialization;
  let initializationStarted;
  const started = new Promise(resolve => { initializationStarted = resolve; });
  let recognized = 0;
  let terminated = 0;
  globalThis.createImageBitmap = async () => ({width: 10, height: 10, close() {}});
  globalThis.document = {createElement: () => ({getContext: () => ({fillRect() {}, drawImage() {}}), toBlob: cb => cb(new Blob(['image']))})};
  globalThis.Tesseract = {createWorker: () => {
    initializationStarted();
    return new Promise(resolve => { finishInitialization = () => resolve({
      recognize: async () => { recognized++; return {data: {text: '不應出現'}}; },
      terminate: async () => { terminated++; }
    }); });
  }};
  try {
    const controller = new AbortController();
    const result = recognizeImage(new Blob(['image']), controller.signal);
    await started;
    controller.abort();
    finishInitialization();
    await assert.rejects(result, {name: 'AbortError'});
    assert.equal(recognized, 0);
    assert.equal(terminated, 1);
  } finally {
    for (const [key, value] of Object.entries(previous)) {
      if (value === undefined) delete globalThis[key];
      else globalThis[key] = value;
    }
  }
});

test('取消後等待同一個 Worker 終止 Promise 完成才結束', async () => {
  const previous = {
    createImageBitmap: globalThis.createImageBitmap,
    document: globalThis.document,
    Tesseract: globalThis.Tesseract
  };
  let recognizeStarted;
  const started = new Promise(resolve => { recognizeStarted = resolve; });
  let rejectRecognition;
  let finishTermination;
  let terminations = 0;
  globalThis.createImageBitmap = async () => ({width: 10, height: 10, close() {}});
  globalThis.document = {createElement: () => ({getContext: () => ({fillRect() {}, drawImage() {}}), toBlob: cb => cb(new Blob(['image']))})};
  globalThis.Tesseract = {createWorker: async () => ({
    recognize: () => { recognizeStarted(); return new Promise((_, reject) => { rejectRecognition = reject; }); },
    terminate: () => { terminations++; rejectRecognition(new Error('stopped')); return new Promise(resolve => { finishTermination = resolve; }); }
  })};
  try {
    const controller = new AbortController();
    const operation = recognizeImage(new Blob(['image']), controller.signal);
    await started;
    controller.abort();
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(terminations, 1);
    let settled = false;
    void operation.finally(() => { settled = true; }).catch(() => {});
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(settled, false);
    finishTermination();
    await assert.rejects(operation, {name: 'AbortError'});
    assert.equal(terminations, 1);
    assert.equal(settled, true);
  } finally {
    for (const [key, value] of Object.entries(previous)) {
      if (value === undefined) delete globalThis[key];
      else globalThis[key] = value;
    }
  }
});

test('連續取消辨識後可以重新執行成功，且每個 Worker 只終止一次', async () => {
  const previous = {
    createImageBitmap: globalThis.createImageBitmap,
    document: globalThis.document,
    Tesseract: globalThis.Tesseract
  };
  const started = [];
  const workers = [];
  globalThis.createImageBitmap = async () => ({width: 12, height: 12, close() {}});
  globalThis.document = {createElement: () => ({getContext: () => ({fillRect() {}, drawImage() {}}), toBlob: cb => cb(new Blob(['image']))})};
  globalThis.Tesseract = {createWorker: async () => {
    const worker = {terminations: 0, reject: undefined};
    workers.push(worker);
    return {
      recognize: () => {
        if (workers.length === 3) return Promise.resolve({data: {text: '重新開始成功'}});
        return new Promise((_, reject) => {
          worker.reject = reject;
          started[workers.length - 1]?.();
        });
      },
      terminate: async () => {
        worker.terminations++;
        worker.reject?.(new Error('cancelled'));
      }
    };
  }};
  try {
    for (let index = 0; index < 2; index++) {
      let notifyStarted;
      const enteredRecognition = new Promise(resolve => { notifyStarted = resolve; });
      started.push(notifyStarted);
      const controller = new AbortController();
      const operation = recognizeImage(new Blob(['image']), controller.signal);
      await enteredRecognition;
      controller.abort();
      await assert.rejects(operation, {name: 'AbortError'});
    }
    assert.equal(await recognizeImage(new Blob(['image'])), '重新開始成功');
    assert.deepEqual(workers.map(worker => worker.terminations), [1, 1, 1]);
  } finally {
    for (const [key, value] of Object.entries(previous)) {
      if (value === undefined) delete globalThis[key];
      else globalThis[key] = value;
    }
  }
});

test('OCR releases canvas after asynchronous encoding on success and failure', async () => {
  const previous = {createImageBitmap: globalThis.createImageBitmap, document: globalThis.document, Tesseract: globalThis.Tesseract};
  try {
    for (const succeeds of [true, false]) {
      let closed = false;
      let finishEncoding;
      const canvas = {width: 0, height: 0, getContext: (type, options) => {
        assert.equal(type, '2d');
        assert.deepEqual(options, {alpha: false, willReadFrequently: true});
        return {fillRect() {}, drawImage() {}};
      }, toBlob: callback => { finishEncoding = callback; }};
      globalThis.createImageBitmap = async () => ({width: 100, height: 50, close() { closed = true; }});
      globalThis.document = {createElement: () => canvas};
      globalThis.Tesseract = {createWorker: async () => {
        assert.equal(closed, true);
        assert.equal(canvas.width, 0);
        assert.equal(canvas.height, 0);
        return {recognize: async () => ({data: {text: 'success'}}), terminate: async () => {}};
      }};
      const result = recognizeImage(new Blob(['image']));
      await new Promise(resolve => setImmediate(resolve));
      assert.equal(canvas.width, 100);
      assert.equal(canvas.height, 50);
      finishEncoding(succeeds ? new Blob(['image']) : null);
      if (succeeds) assert.equal(await result, 'success');
      else await assert.rejects(result);
      assert.equal(closed, true);
      assert.equal(canvas.width, 0);
      assert.equal(canvas.height, 0);
    }
  } finally {
    for (const [key, value] of Object.entries(previous)) {
      if (value === undefined) delete globalThis[key];
      else globalThis[key] = value;
    }
  }
});
