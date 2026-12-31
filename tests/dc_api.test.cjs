const {test} = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const code = require("fs").readFileSync("sandbox_data/static/js/dc-api.js","utf8");
const protocol = "openid4vp-v1-signed";
const digital = {requests: [{protocol, data:{request:"signed"}}]};
function setup(mode) {
  const elements = {"dc-open":{}, "dc-options":{textContent:JSON.stringify(digital)}, message:{}, status:{}, "dc-fallback":{}};
  const calls = [];
  const ctx = {
    window:{isSecureContext:true,DigitalCredential:{userAgentAllowsProtocol:p=>p===protocol && mode!=="unsupported"}},
    document:{getElementById:id=>elements[id]},
    navigator:{credentials:{get:async options=>{
      calls.push("get");
      assert.equal(JSON.stringify(options.digital),JSON.stringify(digital));
      if(mode==="cancel") throw new Error();
      return {protocol:mode==="wrong"?"unknown":protocol, data:mode==="error"?{error:"access_denied"}:{response:"encrypted"}};
    }}},
    fetch:async(url,params)=>{calls.push(JSON.parse(params.body));if(mode==="lost") throw new Error();return {ok:true};}
  };
  vm.runInNewContext(code,ctx);
  ctx.setupDigitalPresentation("/local","csrf","token",mode==="expired"?"2001-01-01":"2099-01-01",()=>calls.push("poll"));
  return {button:elements["dc-open"],calls};
}
for(const mode of ["success","lost","error","cancel","unsupported","expired","wrong"]) test(mode, async()=>{
  const {button,calls}=setup(mode);
  assert.equal(calls.length,0);
  await Promise.all([button.onclick?.(),button.onclick?.()]);
  if(["unsupported","expired"].includes(mode)) assert.deepEqual(calls,[]);
  else if(["cancel","wrong"].includes(mode)) assert.deepEqual(calls,["get"]);
  else assert.deepEqual(calls,["get",mode==="error"?{error:"access_denied"}:{response:"encrypted"},"poll"]);
});

for (const chosen of ["org-iso-mdoc", protocol]) test("auto: " + chosen, async () => {
  const options = {requests: [...digital.requests, {protocol:"org-iso-mdoc", data:{deviceRequest:"signed",encryptionInfo:"info"}}]};
  const elements = {"dc-open":{}, "dc-selected":{}, "dc-options":{textContent:JSON.stringify(options)}, message:{}, status:{}, "dc-fallback":{}};
  const calls = [];
  const ctx = {
    window:{isSecureContext:true, DigitalCredential:{userAgentAllowsProtocol:p=>p===chosen}},
    document:{getElementById:id=>elements[id]},
    navigator:{credentials:{get:async input=>{
      calls.push(input.digital.requests.map(x=>x.protocol).join(","));
      return {protocol:chosen,data:JSON.stringify({response:"encrypted"})};
    }}},
    fetch:async(url,params)=>{calls.push(JSON.parse(params.body));return {ok:true};}
  };
  vm.runInNewContext(code,ctx);
  ctx.setupDigitalPresentation("/local","csrf","token","2099-01-01",()=>calls.push("poll"));
  await elements["dc-open"].onclick();
  assert.deepEqual(calls,["openid4vp-v1-signed,org-iso-mdoc",{response:"encrypted"},"poll"]);
  assert.ok(elements["dc-selected"].textContent.includes(chosen));
});
