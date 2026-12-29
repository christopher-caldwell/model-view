const {chromium}=require('playwright')
const {spawn,execFileSync}=require('node:child_process')
const {createInterface}=require('node:readline')
const {once}=require('node:events')
const fs=require('node:fs'), path=require('node:path'), assert=require('node:assert/strict')
async function main(){
 const dir=fs.realpathSync(fs.mkdtempSync(path.join(require('node:os').tmpdir(),'picker-')))
 const manifest=process.argv[2] && JSON.parse(fs.readFileSync(process.argv[2]))
 const python=manifest?.command || 'python3'
 const panel=path.resolve('smaller-talk/panel.py')
 if(manifest){
  assert.equal(manifest.id,'model-view')
  assert.equal(manifest.include_chat_id ?? false,false)
  assert.deepEqual(manifest.args.slice(0,-1),[panel,'--project-picker','--store'])
 }
 // Always substitute a disposable store, even for the installed registration.
 const backend=path.resolve('backend/model.py')
 const browser=await chromium.launch({channel:'chrome'})
 async function open(project,run){
  const helper=spawn(python,[panel,'--project-picker','--store',dir],{stdio:['pipe','pipe','inherit']})
  const events=createInterface({input:helper.stdout})[Symbol.asyncIterator]()
  const next=async()=>{
   const event=await Promise.race([
    events.next(),
    new Promise((_,reject)=>setTimeout(()=>reject(Error('Panel event timed out')),8000).unref())
   ])
   assert(!event.done,'Panel exited before sending its event')
   return JSON.parse(event.value)
  }
  const page=await browser.newPage({viewport:{width:320,height:600}})
  page.setDefaultTimeout(6000)
  try{
   helper.stdin.write(JSON.stringify({type:'open',protocol:1,project:path.join(dir,project)})+'\n')
   await page.goto((await next()).url)
   await page.waitForSelector('form')
   return await run(page,async(button='#start')=>{
    await page.click(button)
    const event=await next()
    assert.equal(event.type,'draft')
    const snapshot=event.text.split('"')[1]
    assert(snapshot.startsWith(dir+path.sep))
    const packet=JSON.parse(fs.readFileSync(snapshot))
    assert.equal(packet.guide,path.resolve('docs/agent.md'))
    return packet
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
  let exported
  const id=await open('A',async(page,draft)=>{
   await create(page,'Test <a>')
   await page.waitForSelector('#start')
   await page.reload()
   return (await draft()).model
  })
  await open('A',async(page,draft)=>{
   assert.equal(await page.locator('nav button').innerText(),'Test <a>')
   await create(page,'test <a>')
   await page.getByText(/already|in use/).waitFor()
   await page.click('nav button')
   const packet=await draft()
   assert.equal(packet.model,id)
   const store=path.join(dir,'projects',require('node:crypto').createHash('sha256').update(fs.realpathSync(dir)+'/A').digest('hex'))
   const args=[backend,'--store',store,'--model',id]
   assert.equal(packet.tool,execFileSync(python,['-c','import shlex,sys;print(shlex.join([sys.executable,*sys.argv[1:]]))',...args],{encoding:'utf8'}).trim())
   const source=path.resolve('examples/box.py'),scene=path.join(dir,'box.json')
   execFileSync(python,[source,scene])
   execFileSync(python,[...args,'save','--base','0','--source',source,'--scene',scene,'--title','Block','--note','Test'])
   await page.waitForSelector('#versions[data-edit="1"]')
   const bundle=await page.request.get(new URL('/app.js',page.url()).href)
   assert.equal(bundle.headers()['cache-control'],'no-store')
   assert.deepEqual(await bundle.body(),fs.readFileSync('viewer/app.js'))
   await page.mouse.click(160,300)
   await page.fill('#comment','Check this block')
   const note=await draft('#copy')
   assert.equal(note.model,id)
   assert.equal(note.edit,1)
   assert.equal(note.comment,'Check this block')
   assert.equal(note.picks[0].ref.split('/')[2],'block')
   const revised=path.join(dir,'revised.py')
   const code=fs.readFileSync(source,'utf8').replace('length=40','length=52')
   assert.match(code,/length=52/)
   fs.writeFileSync(revised,code)
   execFileSync(python,[revised,scene])
   const cli=(...cmd)=>JSON.parse(execFileSync(python,[...args,...cmd]))
   assert.equal(cli('save','--base',String(note.edit),'--source',revised,'--scene',scene,'--title','Block','--note','Length 52').edit,2)
   await page.waitForSelector('#versions[data-edit="2"]')
   exported=cli('export','2','--format','3mf','--output-dir',dir).path
   assert.equal(cli('history').head,2)
  })
  await open('A',async(page)=>{
   await page.click('nav button')
   await page.waitForSelector('#versions[data-edit="2"]')
  })
  await open('B',async(page,draft)=>{
   assert.equal(await page.locator('nav button').count(),0)
   await create(page,'Test <a>')
   assert.notEqual((await draft()).model,id)
   await page.setInputFiles('#meshFile',exported)
   await page.waitForSelector('#versions[data-edit="1"]')
   await page.mouse.click(160,300)
   const imported=await draft('#copy')
   assert.notEqual(imported.model,id)
   assert.equal(imported.picks[0].ref.split('/')[2],'block')
   const store=path.join(dir,'projects',require('node:crypto').createHash('sha256').update(dir+'/B').digest('hex'))
   const data=JSON.parse(execFileSync(python,[backend,'--store',store,'--model',imported.model,'scene','1']))
   const xs=data.shapes.block['mesh-1'][1].filter((_,i)=>i%3===0)
   assert.equal(Math.max(...xs)-Math.min(...xs),52)
  })
  console.log('Project picker: create, reload, reopen, duplicate handling, escaping, isolation, live edit, bundle, annotation, revision, export and reimport passed')
 }finally{await browser.close();fs.rmSync(dir,{recursive:true,force:true})}
}
main().catch(err=>{console.error(err);process.exitCode=1})
