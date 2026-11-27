const test = require("node:test");
const assert = require("node:assert/strict");
const Core = require("../ui/core.js");

test("provider-neutral message arrays and typed content", () => {
  const data = {messages: [
    {role:"system",content:"DO NOT EXPORT"},
    {role:"user",id:"u-1",content:[{type:"input_text",text:"Question"},{type:"image_url",image_url:{url:"x"}}]},
    {role:"tool",content:"PRIVATE TOOL DATA"},
    {role:"assistant",id:"a-1",content:"Answer"}
  ]};
  const records = Core.parseFile("messages.json", JSON.stringify(data));
  assert.deepEqual(records.map(x => x.text), ["Question", "Answer"]);
  assert.equal(records[0].message_id, "u-1");
  assert.equal(records[0].provider, "messages");
  assert.equal(records[0].selected, false);
});

test("Gemini API contents and role=model are normalized", () => {
  const data = {contents: [
    {role:"user",parts:[{text:"Question"},{inline_data:{data:"unimported"}}]},
    {role:"model",parts:[{text:"Answer"}]}
  ]};
  const records = Core.parseFile("gemini-api.json", JSON.stringify(data));
  assert.deepEqual(records.map(x=>x.role), ["user","assistant"]);
  assert.deepEqual(records.map(x=>x.text), ["Question","Answer"]);
  assert.equal(records[0].provider, "gemini-api");
});

test("multiple conversations and OpenAI responses input", () => {
  const many = {conversations:[
    {id:"c1",title:"One",messages:[{role:"user",content:"first"}]},
    {id:"c2",title:"Two",messages:[{role:"assistant",content:"second"}]}
  ]};
  assert.deepEqual(Core.parseFile("conversations.json",JSON.stringify(many)).map(x=>x.source_id),
    ["c1","c2"]);
  assert.equal(Core.parseFile("request.json",JSON.stringify({input:[
    {role:"user",content:[{type:"input_text",text:"New prompt"}]}
  ]}))[0].text, "New prompt");
});

test("selected JSONL records roundtrip without provider loss", () => {
  const records=Core.parseFile("gemini-api.json",JSON.stringify({contents:[
    {role:"model",parts:[{text:"An answer"}]}
  ]}));
  records[0].selected=true;
  const pack=Core.pack(records,false);
  const stream=Core.toJSONL(pack);
  const reread=Core.parseFile("transfer.jsonl",stream);
  assert.equal(reread.length,1);
  assert.equal(reread[0].provider,"gemini-api");
  assert.equal(reread[0].text,"An answer");
  assert.equal(reread[0].selected,false);
});

test("unknown provider files fail rather than pretending to be compatible", () => {
  assert.throws(()=>Core.parseFile("history.json",JSON.stringify({events:[
    {type:"page_view",title:"Gemini activity"}
  ]})),/Unrecognized/);
  assert.throws(()=>Core.parseFile("messages.json",JSON.stringify({messages:[
    {role:"tool",content:"private"}
  ]})),/No supported/);
});

test("plain TXT and NDJSON work without a provider export format", () => {
  const note = Core.parseFile("agent-transcript.txt", "Locally saved session");
  assert.equal(note[0].role, "note");
  assert.equal(note[0].provider, "text");
  const stream = '{"source":"note","role":"note","text":"Reimported","provider":"local-agent"}\n';
  const records = Core.parseFile("context.ndjson", stream);
  assert.equal(records.length, 1);
  assert.equal(records[0].provider, "local-agent");
});

test("hidden thinking, malformed packs and unknown schemas fail safely", () => {
  const records = Core.parseFile("gemini.json", JSON.stringify({contents: [{role:"model", parts:[
    {text:"hidden", thought:true}, {text:"visible"}
  ]}]}));
  assert.deepEqual(records.map(x=>x.text), ["visible"]);
  assert.deepEqual(Core.claude([{chat_messages:[{sender:"assistant",text:"private fallback",
    content:[{type:"thinking",thinking:"hidden"}]}]}]), []);
  assert.deepEqual(Core.chatgpt([{mapping:{a:{message:{author:{role:"assistant"},
    content:{content_type:"thoughts",parts:["hidden"]}}}}}]), []);
  const item = {id:"a",source:"note",role:"note",text:"value"};
  assert.throws(()=>Core.mindportPack({schema:"mindport.context-pack.v1",items:[item,item]}), /duplicate/);
  assert.throws(()=>Core.parseFile("other.json",JSON.stringify({schema:"other.governed-pack.v2",
    messages:[{role:"user",content:"must not be coerced"}]})), /Mindport context pack/);
  const pack = Core.pack([{provider:"sk-abcdefghijklmnopqrstuvwxyz1234",source:"note",source_id:"n",
    message_id:"m",role:"note",edited:"approved",timestamp:"password: secret1234",selected:true}],false);
  assert.doesNotMatch(JSON.stringify(pack), /sk-abcdefghijklmnopqrstuvwxyz1234|secret1234/);
});

test("governance fields cannot be silently discarded in text interchange", () => {
  const item = {id:"a",source:"note",role:"note",text:"restricted"};
  const root = {schema:"mindport.context-pack.v1",items:[item]};
  for (const bad of [{...root,recipient:"owner"}, {...root,privacy:{local_only:"yes"}},
      {...root,items:[{...item,scope:"owner"}]}, {...root,items:[{...item,origin_index:0}]},
      {...root,items:[{...item,timestamp:Infinity}]},
      {...root,items:[{...item,timestamp:1e20}]}]) {
    assert.throws(()=>Core.mindportPack(bad));
    assert.throws(()=>Core.toJSONL(bad));
  }
  const {id,...row}=item;
  assert.throws(()=>Core.jsonl(JSON.stringify({...row,schema:"governed.v2",scope:"owner"})),/Unsupported/);
  assert.throws(()=>Core.messageInterchange({schema:"governed.v2",messages:[{role:"user",content:"private"}]}),/Declared schema/);
});
