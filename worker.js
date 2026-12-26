import {loadPyodide} from "./pyodide.mjs"
async function start() {
  const py = await loadPyodide({indexURL:new URL(".",location.href).href})
  py.unpackArchive(await (await fetch("engine.zip")).arrayBuffer(),"zip")
  await py.runPythonAsync(await (await fetch("demo.py")).text())
  postMessage({ready:true})
  return py.globals.get("respond")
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

