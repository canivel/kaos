package com.canivel.kaos.localreview;

import android.util.Base64;
import java.util.Arrays;
import javax.crypto.Cipher;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;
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
    private String relayClient;
    private SecretKeySpec relayKey;

    private static byte[] concat(byte[] first, byte[] second) {
        byte[] joined = Arrays.copyOf(first, first.length + second.length);
        System.arraycopy(second, 0, joined, first.length, second.length);
        return joined;
    }
    private KeyPair keys;
    private String device;
    boolean chat;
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
        byte[] nonce = null;
        if (relayKey != null) {
            String prefix = (System.currentTimeMillis()/1000L) + "\n" + authorization + "\n";
            Cipher box = Cipher.getInstance("AES/GCM/NoPadding");
            box.init(Cipher.ENCRYPT_MODE, relayKey);
            nonce = box.getIV();
            if (nonce.length != 12) throw new IOException();
            box.updateAAD("kaos-request-v1".getBytes(StandardCharsets.UTF_8));
            body = concat(nonce, box.doFinal(concat(prefix.getBytes(StandardCharsets.UTF_8), body)));
            authorization = "Relay " + relayClient;
        }
        HttpURLConnection c=(HttpURLConnection) endpoint.openConnection(Proxy.NO_PROXY);
        try {
            c.setConnectTimeout(4000);
            c.setReadTimeout(6000);
            c.setInstanceFollowRedirects(false);
            c.setUseCaches(false);
            c.setDoOutput(true);
            c.setRequestMethod("POST");
            c.setFixedLengthStreamingMode(body.length);
            c.setRequestProperty("Content-Type",relayKey == null ? "application/json" : "application/octet-stream");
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
                if (relayKey != null) {
                    byte[] packet = all.toByteArray();
                    if (packet.length < 29) throw new IOException();
                    Cipher box = Cipher.getInstance("AES/GCM/NoPadding");
                    box.init(Cipher.DECRYPT_MODE, relayKey, new GCMParameterSpec(128,packet,0,12));
                    box.updateAAD(concat("kaos-response-v1".getBytes(StandardCharsets.UTF_8),nonce));
                    byte[] plain = box.doFinal(packet,12,packet.length-12);
                    if (plain[0] == 0) throw new SecurityException();
                    if (plain[0] != 1) throw new IOException();
                    return new JSONObject(new String(plain,1,plain.length-1,StandardCharsets.UTF_8));
                }
                return new JSONObject(all.toString("UTF-8"));
            }
        } finally { c.disconnect(); }
    }

    String confirmation() {
        return "Compare device ID " + device + " with Kaos before confirming on your computer.";
    }

    void pair(String code,int port) throws Exception {
        relayClient = null;
        relayKey = null;
        if (code.matches("k4(\\.[a-zA-Z0-9_-]{43}){3}")) {
            String[] parts = code.split("\\.");
            relayClient = parts[1];
            relayKey = new SecretKeySpec(Base64.decode(parts[2], Base64.URL_SAFE | Base64.NO_WRAP | Base64.NO_PADDING), "AES");
            code = parts[3];
        }
        if (!code.matches("[a-zA-Z0-9_-]{43}") || port<1 || port>65535) throw new IOException();
        endpoint=new URL("http://127.0.0.1:"+port+"/v1/"+(relayKey == null ? "build" : "relay/send"));
        KeyPairGenerator generator=KeyPairGenerator.getInstance("EC");
        generator.initialize(new ECGenParameterSpec("secp256r1"));
        keys=generator.generateKeyPair();
        ECPublicKey publicKey=(ECPublicKey)keys.getPublic();
        String publicPoint=String.format(Locale.ROOT,"04%064x%064x",
                publicKey.getW().getAffineX(),publicKey.getW().getAffineY());
        byte[] body=new JSONObject().put("action","pair").put("name","Kaos Android")
                .put("public",publicPoint).toString().getBytes(StandardCharsets.UTF_8);
        JSONObject pair=post(body,"Bearer "+code);
        device=pair.getString("device");
        chat="chat".equals(pair.optString("role"));
        sequence=0;
    }

    JSONObject send(String action,String ticket,String text) throws Exception {
        JSONObject data=new JSONObject().put("device",device).put("sequence",++sequence)
                .put("action",action);
        if (ticket!=null) data.put(action.equals("status") ? "after" : "ticket",ticket);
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
