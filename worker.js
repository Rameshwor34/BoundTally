import {loadPyodide} from "./pyodide.mjs"
async function resource(name,format){
  const response=await fetch(name)
  if(!response.ok)throw Error("Analysis resource unavailable")
  return response[format]()
}
async function start() {
  const [py,engine,script]=await Promise.all([
    loadPyodide({indexURL:new URL(".",location.href).href}),
    resource("engine.zip","arrayBuffer"),
    resource("demo.py","text")
  ])
  py.unpackArchive(engine,"zip")
  await py.runPythonAsync(script)
  const respond=py.globals.get("respond")
  postMessage({ready:true})
  return respond
}
const ready = start().catch(error => postMessage({fatal:String(error)}))
onmessage = async ({data}) => {
  try {
    const respond = await ready
    postMessage(JSON.parse(respond(JSON.stringify(data))))
  } catch (error) {
    postMessage({error:String(error).split("\n").filter(Boolean).pop()})
  }
}
