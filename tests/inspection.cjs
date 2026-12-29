const {chromium}=require('playwright')
const assert=require('node:assert/strict')
const {execFileSync,spawn}=require('node:child_process')
const {once}=require('node:events')
const {createInterface}=require('node:readline')
const fs=require('node:fs')
const path=require('node:path')

async function test(){
 const dir=fs.mkdtempSync(path.join(require('node:os').tmpdir(),'model-view-check-'))
 const args=['backend/model.py','--store',dir]
 const cli=(...extra)=>JSON.parse(execFileSync('python3',[...args,...extra],{encoding:'utf8'}))
 let proc,browser
 try{
  const {id,model}=cli('init')
  assert.equal(cli('init','--id',id).model,model)
  args.push('--model',model)
  const scene=path.join(dir,'box.json')
  execFileSync('python3',['examples/box.py',scene])
  const save=['save','--base','0','--source','examples/box.py','--scene',scene,'--title','Box','--note','First box']
  assert.equal(cli(...save).edit,1)
  assert.throws(()=>execFileSync('python3',[...args,...save],{stdio:'pipe'}))
  proc=spawn('python3',[...args,'open','--no-browser'],{stdio:['ignore','pipe','inherit'],env:{...process.env,HOME:dir}})
  const [url]=await once(createInterface({input:proc.stdout}),'line')
  browser=await chromium.launch({channel:'chrome'})
  const page=await browser.newPage({viewport:{width:640,height:520}})
  page.setDefaultTimeout(6000)
  await page.goto(url)
  await page.locator('#versions[data-edit="1"]').waitFor()
  await page.mouse.move(320,260)
  await page.getByText('Block',{exact:true}).waitFor()
  await page.mouse.click(320,260)
  assert(await page.locator('aside').isHidden())
  await page.click('#export')
  await page.click('#exportDialog .primary')
  await page.getByText(/Saved Box-edit-1-block.3mf/).waitFor()
  assert(fs.existsSync(path.join(dir,'Downloads','Model View','Box-edit-1-block.3mf')))
  assert.equal(await page.isVisible('#revealExport'),process.platform==='darwin')
  if(process.platform==='darwin'){
   fs.unlinkSync(path.join(dir,'Downloads','Model View','Box-edit-1-block.3mf'))
   await page.click('#revealExport')
   await page.getByText(/moved or deleted/).waitFor()
  }
  await page.click('#cancelExport')
  await page.click('#export')
  assert(await page.isHidden('#revealExport'))
  await page.click('#cancelExport')
  await page.click('#versions')
  assert.equal(await page.locator('section form').count(),0)
  assert.equal(await page.getByText(/context to draft|Copy model context/).count(),0)
  const statuses=await page.evaluate(async()=>Promise.all(['draft','marks','undo','redo','restore','publish'].map(async route=>{
   const res=await fetch('/'+route,{method:'POST',headers:{'X-Panel':document.querySelector('meta[name=panel]').content},body:'{}'})
   return res.status
  })))
  assert(statuses.every(code=>code===403))
  assert.equal(cli('history').head,1)
  console.log('Independent CLI, stale edit rejection, inspection and API restrictions passed')
 }finally{
  await browser?.close()
  if(proc&&proc.exitCode===null){const exit=once(proc,'exit');proc.kill();await exit}
  fs.rmSync(dir,{recursive:true,force:true})
 }
}
test().catch(e=>{console.error(e);process.exitCode=1})
