'use strict';
// node tests/qr.cjs
// Optional independent scan: node tests/qr.cjs --decode
// --decode needs a local Python with Pillow and zxing-cpp (PYTHON or python).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const {spawnSync} = require('node:child_process');
const env = vm.createContext(Object.create(null));
vm.runInContext(fs.readFileSync(path.join(__dirname, '..', 'qr.js'), 'utf8'), env);
const draw = env.drawProductQR;
assert.equal(typeof draw, 'function');

const width = 270, raster = Buffer.alloc(width * width);
const context = {
  fillRect(x,y,w,h) {
    assert([x,y,w,h].every(Number.isInteger));
    assert(x >= 0 && y >= 0 && x + w <= width && y + h <= width);
    assert(['#fff','#000'].includes(this.fillStyle));
    const shade = this.fillStyle === '#fff' ? 255 : 0;
    for (let j = y; j < y+h; j++) raster.fill(shade, j*width+x, j*width+x+w);
  }
};
const canvas = {getContext(type){assert.equal(type,'2d');return context}};
const products = [
  ['https://item.taobao.com/item.htm?id=', '&skuId='],
  ['https://detail.tmall.com/item.htm?id=', '&skuId='],
  ['https://mobile.yangkeduo.com/goods.html?goods_id=', '&sku_id='],
  ['https://www.goofish.com/item?id=', '']
];
const samples = [];
for (const [prefix, sku] of products) {
  for (const id of ['12345', '12345678901234567890', '000001234567']) {
    samples.push(prefix+id);
    if (sku) samples.push(prefix+id+sku+'1', prefix+id+sku+'09876543210987654321');
  }
}
const scans=[];
for (const url of samples) {
  assert.equal(draw(canvas,url),true,url);
  assert.equal(canvas.width,width);assert.equal(canvas.height,width);
  assert(raster.includes(0));
  for (let y=0;y<width;y++) for(let x=0;x<width;x++) {
    if (Math.min(x,y,width-x-1,width-y-1)<24) assert.equal(raster[y*width+x],255);
  }
  scans.push([url,raster.toString('base64')]);
}

const invalid=[null, {}, 12345, undefined, 'javascript:void(0)', 'https://item.jd.com/12345.html'];
for (const [prefix, sku] of products) {
  const valid=prefix+'12345';
  invalid.push(prefix+'1234',prefix+'1'.repeat(21),prefix+'１２３４５',valid+'\n', valid+'#extra', valid+'&ref=abc',
      valid.replace('https://','http://'),valid.replace('.com/','.com.example/'),
      valid.replace('https://','https://invalid@'),valid.replace('https://','https://example.invalid/'),
      valid+'&id=65432',valid+'%20',valid+' ');
  if(sku)invalid.push(valid+sku, valid+sku+'1'.repeat(21),valid+sku+'-1',valid+sku+'1&auth=demo',
      valid+(sku==='&skuId='?'&sku_id=':'&skuId=')+'1');
  else invalid.push(valid+'&skuId=5',valid+'&sku_id=5');
}
for (const url of invalid) {
  raster.fill(0);
  assert.equal(draw(canvas,url),false);
  assert(raster.every(x=>x===255),'Stale QR must be removed');
}
assert.equal(draw(null,samples[0]),false);
assert.equal(draw({getContext(){return null}},samples[0]),false);
console.log('PASS',samples.length,'product links,',invalid.length,'invalid inputs, margins and reset');
if (process.argv.includes('--decode')) {
  const decoder = [
    'import base64, json, sys, zxingcpp',
    'from PIL import Image',
    'for url, pixels in json.load(sys.stdin):',
    '    image = Image.frombytes("L", (270, 270), base64.b64decode(pixels))',
    '    for edge in [270,225,180]:',
    '        result = zxingcpp.read_barcode(image.resize((edge, edge)), formats=zxingcpp.BarcodeFormat.QRCode)',
    '        if not result or result.text != url: raise RuntimeError((url, edge))'
  ].join('\n');
  const r=spawnSync(process.env.PYTHON || 'python',['-c',decoder],{input:JSON.stringify(scans),encoding:'utf8'});
  if(r.error) throw r.error;
  assert.equal(r.status,0,r.stderr);
  console.log('PASS',3*samples.length,'independent offline scans, including mobile display sizes');
}
