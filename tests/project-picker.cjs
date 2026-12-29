const {chromium}=require('playwright')
const {spawn}=require('node:child_process')
const {createInterface}=require('node:readline')
const {once}=require('node:events')
const fs=require('node:fs'), path=require('node:path'), assert=require('node:assert/strict')
async function main(){
 const dir=fs.mkdtempSync(path.join(require('node:os').tmpdir(),'picker-'))
 const browser=await chromium.launch({channel:'chrome'})
 async function open(project,run){
  const helper=spawn('python3',['smaller-talk/panel.py','--project-picker','--store',dir],{stdio:['pipe','pipe','inherit']})
  const events=createInterface({input:helper.stdout})[Symbol.asyncIterator]()
  const next=async()=>JSON.parse((await events.next()).value)
  const page=await browser.newPage({viewport:{width:320,height:600}})
  page.setDefaultTimeout(6000)
  try{
   helper.stdin.write(JSON.stringify({type:'open',protocol:1,project:path.join(dir,project)})+'\n')
   await page.goto((await next()).url)
   await page.waitForSelector('form')
   return await run(page,async()=>{
    await page.click('#start')
    const event=await next()
    assert.equal(event.type,'draft')
    return JSON.parse(fs.readFileSync(event.text.split('"')[1])).model
   })
  }finally{
   await page.close()
   helper.stdin.end()
   if(helper.exitCode===null)await once(helper,'exit')
  }
 }
 const create=async(page,name)=>{
  await page.fill('input',name)
  await page.click('form button')
 }
 try{
  const id=await open('A',async(page,draft)=>{
   await create(page,'Test <a>')
   await page.waitForSelector('#start')
   await page.reload()
   return draft()
  })
  await open('A',async(page,draft)=>{
   assert.equal(await page.locator('nav button').innerText(),'Test <a>')
   await create(page,'test <a>')
   await page.getByText(/already|in use/).waitFor()
   await page.click('nav button')
   assert.equal(await draft(),id)
  })
  await open('B',async(page,draft)=>{
   assert.equal(await page.locator('nav button').count(),0)
   await create(page,'Test <a>')
   assert.notEqual(await draft(),id)
  })
  console.log('Project picker: create, reload, reopen, duplicate handling, escaping, isolation and draft references passed')
 }finally{await browser.close();fs.rmSync(dir,{recursive:true,force:true})}
}
main().catch(err=>{console.error(err);process.exitCode=1})
