package com.canivel.kaos.localreview;

import org.json.JSONObject;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.Proxy;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.security.Signature;
import java.security.interfaces.ECPublicKey;
import java.security.spec.ECGenParameterSpec;
import java.util.Locale;

/** Session credentials remain in memory. Only a single executor calls this class. */
final class Session {
    private URL endpoint;
    private KeyPair keys;
    private String device;
    private long sequence;

    private static String hex(byte[] raw) {
        StringBuilder output = new StringBuilder();
        for (byte b : raw) output.append(String.format(Locale.ROOT, "%02x", b & 255));
        return output.toString();
    }

    // The host expects a fixed width P-256 pair, while Android returns DER.
    static byte[] signature(byte[] der) throws IOException {
        byte[] result = new byte[64];
        if (der.length < 8 || der[0] != 48 || der[1] != der.length-2) throw new IOException();
        int cursor=2;
        for (int base=0; base<64; base+=32) {
            if (cursor+2 > der.length || der[cursor++] != 2) throw new IOException();
            int size=der[cursor++] & 255;
            if (size<1 || size>33 || cursor+size>der.length) throw new IOException();
            if (size==33) {
                if (der[cursor++]!=0) throw new IOException();
                size=32;
            }
            System.arraycopy(der,cursor,result,base+32-size,size);
            cursor+=size;
        }
        if (cursor!=der.length) throw new IOException();
        return result;
    }

    private JSONObject post(byte[] body, String authorization) throws Exception {
        if (body.length>4096) throw new IOException();
        HttpURLConnection c=(HttpURLConnection) endpoint.openConnection(Proxy.NO_PROXY);
        try {
            c.setConnectTimeout(4000);
            c.setReadTimeout(6000);
            c.setInstanceFollowRedirects(false);
            c.setUseCaches(false);
            c.setDoOutput(true);
            c.setRequestMethod("POST");
            c.setFixedLengthStreamingMode(body.length);
            c.setRequestProperty("Content-Type","application/json");
            c.setRequestProperty("Authorization",authorization);
            try (OutputStream stream=c.getOutputStream()) { stream.write(body); }
            int status=c.getResponseCode();
            if (status==403) throw new SecurityException();
            if (status!=200) throw new IOException();
            try (InputStream input=c.getInputStream()) {
                byte[] chunk=new byte[8192];
                ByteArrayOutputStream all=new ByteArrayOutputStream();
                for (int n; (n=input.read(chunk))!=-1;) {
                    if (n+all.size()>4_000_000) throw new IOException();
                    all.write(chunk,0,n);
                }
                return new JSONObject(all.toString("UTF-8"));
            }
        } finally { c.disconnect(); }
    }

    void pair(String code,int port) throws Exception {
        if (!code.matches("[a-zA-Z0-9_-]{43}") || port<1 || port>65535) throw new IOException();
        endpoint=new URL("http://127.0.0.1:"+port+"/v1/build");
        KeyPairGenerator generator=KeyPairGenerator.getInstance("EC");
        generator.initialize(new ECGenParameterSpec("secp256r1"));
        keys=generator.generateKeyPair();
        ECPublicKey publicKey=(ECPublicKey)keys.getPublic();
        String publicPoint=String.format(Locale.ROOT,"04%064x%064x",
                publicKey.getW().getAffineX(),publicKey.getW().getAffineY());
        byte[] body=new JSONObject().put("action","pair").put("name","Kaos Android")
                .put("public",publicPoint).toString().getBytes(StandardCharsets.UTF_8);
        device=post(body,"Bearer "+code).getString("device");
        sequence=0;
    }

    JSONObject send(String action,String ticket,String text) throws Exception {
        JSONObject data=new JSONObject().put("device",device).put("sequence",++sequence)
                .put("action",action);
        if (ticket!=null) data.put("ticket",ticket);
        if (text!=null) data.put("text",text);
        byte[] body=data.toString().getBytes(StandardCharsets.UTF_8);
        Signature signer=Signature.getInstance("SHA256withECDSA");
        signer.initSign(keys.getPrivate());
        signer.update(body);
        JSONObject reply=post(body,"Device "+hex(signature(signer.sign())));
        if (action.equals("status") && !reply.optString("state").equals("pending")
                && reply.optInt("version")!=1) throw new IOException();
        if (!action.equals("status") && !action.equals(reply.optString("accepted")))
            throw new IOException();
        return reply;
    }
}
