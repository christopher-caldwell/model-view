const {chromium}=require('playwright')
const {spawn,execFileSync}=require('node:child_process')
const {createInterface}=require('node:readline')
const {once}=require('node:events')
const assert=require('node:assert/strict')
const fs=require('node:fs'),path=require('node:path')

async function test(){
 const dir=fs.mkdtempSync(path.join(require('node:os').tmpdir(),'mv-inspect-'))
 let proc,browser
 try{
  const chat=execFileSync('python3',['tests/review_fixture.py',dir],{
   env:{...process.env,PYTHONPATH:path.resolve('backend')},encoding:'utf8'
  }).trim()
  proc=spawn('python3',['smaller-talk/panel.py','--store',dir],{stdio:['pipe','pipe','inherit'],env:{...process.env,HOME:dir}})
  const ready=once(createInterface({input:proc.stdout}),'line',{signal:AbortSignal.timeout(6000)})
  proc.stdin.write(JSON.stringify({type:'open',protocol:1,project:dir,chat})+'\n')
  const {url}=JSON.parse((await ready)[0])
  browser=await chromium.launch({channel:'chrome'})
  const page=await browser.newPage({viewport:{width:320,height:515}})
  const errors=[]
  page.on('pageerror',e=>errors.push(e.message))
  page.setDefaultTimeout(12000)
  await page.goto(url)
  await page.waitForSelector('#versions[data-edit="2"]')
  const btn=name=>page.getByRole('button',{name,exact:true})
  const mode=async name=>{
   await page.selectOption('#modeName',name)
   assert(await page.locator('#dock').evaluate(d=>d.scrollWidth<=d.clientWidth))
  }
  await page.click('#viewTools')
  await btn('Compare').click()
  await page.getByText(/1 changed · 1 unchanged/).waitFor()
  assert.match(await page.innerText('#readout'),/80 mm³ added/)
  await btn('Before').click();await btn('After').click()
  await mode('Section')
  await btn('X').click();await btn('Flip').click()
  await page.locator('#controls input').press('End')
  assert.match(await page.innerText('#readout'),/50.00 mm/)
  await mode('Parts')
  await page.fill('#controls input','b');await btn('B').click();await btn('Show context').click()
  await mode('Explode');await btn('Z').click()
  await mode('Motion');await page.locator('#controls input').press('End')
  assert.match(await page.innerText('#readout'),/10.0 mm/)
  await btn('Check pose').click()
  await page.getByText(/Surface gap ≈ 20 mm/).waitFor()
  await mode('Stress')
  await page.getByText(/Surface stress/).waitFor()
  await page.locator('#controls input').press('ArrowRight')
  assert.match(await page.innerText('#readout'),/× 2/)
  await btn('Loads').click()
  await mode('Photo overlays')
  await page.selectOption('#controls select','1')
  await page.waitForFunction(()=>document.querySelector('#overlayPhoto')?.naturalWidth===800)
  await page.keyboard.press('Escape')
  assert(await page.isHidden('#dock'))
  assert.equal(await page.locator('#overlayPhoto').count(),0)
  assert.equal(await page.locator('#versions').getAttribute('data-edit'),'2')
  assert.deepEqual(errors,[])
  console.log('Narrow panel: comparison, section, parts, explode, motion, stress, photo overlays and exit passed')
 }finally{
  await browser?.close()
  if(proc){proc.stdin.end();if(proc.exitCode===null)await once(proc,'exit')}
  fs.rmSync(dir,{recursive:true,force:true})
 }
}
test().catch(e=>{console.error(e);process.exitCode=1})
