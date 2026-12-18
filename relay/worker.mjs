// Single-owner trial. Only the Mac has the signing key. A ticket permits
// one role in one random room, for at most an hour. No pairing data on the edge.
const denied = () => new Response(null, {status: 404, headers: {"Cache-Control":"no-store"}});
const decode = value => Uint8Array.from(atob(value.replace(/-/g, "+").replace(/_/g, "/")), c=>c.charCodeAt(0));

async function authenticate(request, publicKey) {
  const match = /^Bearer (kaos1\.([a-f0-9]{32})\.(host|phone)\.(\d{10}))\.([A-Za-z0-9_-]{86})$/.exec(request.headers.get("authorization") || "");
  if (!match || !publicKey) return;
  const [, message, room, role, seconds, signature] = match;
  const expires = Number(seconds)*1000;
  if (expires <= Date.now() || expires > Date.now()+3605000) return;
  const key = await crypto.subtle.importKey("raw", decode(publicKey), {name:"ECDSA",namedCurve:"P-256"}, false, ["verify"]);
  if (await crypto.subtle.verify({name:"ECDSA",hash:"SHA-256"},key,decode(signature),new TextEncoder().encode(message))) {
    return {room,role,expires};
  }
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (request.method!=="GET" || url.pathname!=="/v1/link" || url.search ||
        request.headers.get("upgrade")?.toLowerCase()!=="websocket") return denied();
    let grant;
    try { grant = await authenticate(request,env.VERIFY_KEY); } catch { return denied(); }
    if (!grant) return denied();
    const id = env.PAIRS.idFromName(grant.room);
    // Never forward credentials or a caller-supplied routing header.
    return env.PAIRS.get(id).fetch("https://pair.internal/", { headers:{
      Upgrade:"websocket","X-Role":grant.role,"X-Expires":String(grant.expires)
    }});
  }
};

export class Pair {
  constructor(state) { this.state=state; }

  fetch(request) {
    const role=request.headers.get("X-Role");
    const expires=Number(request.headers.get("X-Expires"));
    if (!["host","phone"].includes(role) || !Number.isSafeInteger(expires) || expires<=Date.now()) return denied();
    const [client,server]=Object.values(new WebSocketPair());
    for (const old of this.state.getWebSockets(role)) old.close(4001,"Replaced");
    this.state.acceptWebSocket(server,[role]);
    server.serializeAttachment({role,expires});
    // One expiry alarm, no periodic timers or polling inside the object.
    this.state.waitUntil(this.state.storage.setAlarm(expires));
    return new Response(null,{status:101,webSocket:client});
  }

  webSocketMessage(socket, packet) {
    const {role,expires}=socket.deserializeAttachment();
    if (Date.now()>=expires) return socket.close(4003,"Expired");
    if (!(packet instanceof ArrayBuffer) || packet.byteLength>(role==="host"?524288:5000) ||
        (packet.byteLength<28 && !(role==="host" && packet.byteLength===1))) {
      return socket.close(1008,"Bad frame");
    }
    const dest=role==="host"?"phone":"host";
    const peer=this.state.getWebSockets(dest).find(s=>s.readyState===1 && s.deserializeAttachment().expires===expires);
    if (!peer) {
      if (role==="phone") socket.close(4004,"Host offline");
      return;
    }
    try {peer.send(packet);} catch { socket.close(1011,"Peer disconnected"); }
  }

  webSocketClose(socket,code) {
    // A clean host shutdown ends the phone session. A dropped connection can reconnect.
    if (socket.deserializeAttachment()?.role==="host" && code===1000 &&
        !this.state.getWebSockets("host").some(ws=>ws!==socket && ws.readyState===1)) {
      for (const phone of this.state.getWebSockets("phone")) phone.close(4003,"Host closed");
    }
    if(socket.readyState===2) socket.close(1000,"Closed");
  }

  webSocketError(socket) { socket.close(1011,"Connection lost"); }

  alarm() {
    for (const socket of this.state.getWebSockets()) socket.close(4003,"Expired");
  }
}
