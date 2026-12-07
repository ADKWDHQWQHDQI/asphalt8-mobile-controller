package com.asphalt8.controller;

import android.content.Context;
import android.content.SharedPreferences;
import android.net.wifi.WifiManager;
import android.text.TextUtils;

import org.json.JSONArray;
import org.json.JSONObject;

import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetAddress;
import java.net.InterfaceAddress;
import java.net.NetworkInterface;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Enumeration;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;

/**
 * Automatically discovers and connects to the PC controller bridge over USB (adb reverse)
 * or Wi-Fi (UDP broadcast discovery on port 8001 + cached LAN IP).
 */
public final class AutoConnector {
    public interface Callback {
        void onStateChanged(String statusLabel, boolean connected, String transport);
        void onMessage(String jsonText);
    }

    private static final String PREFS = "a8_controller_prefs";
    private static final String KEY_LAST_IP = "last_pc_ip";
    private static final String KEY_MANUAL_IP = "manual_pc_ip";
    private static final int HTTP_PORT = 8000;
    private static final int DISCOVERY_PORT = 8001;

    private final Context context;
    private final Callback callback;
    private final SharedPreferences prefs;

    private volatile boolean active = false;
    private volatile boolean forceRediscover = false;
    private volatile long sessionGen = 0L;
    private WsClient client;
    private Thread worker;

    public AutoConnector(Context context, Callback callback) {
        this.context = context.getApplicationContext();
        this.callback = callback;
        this.prefs = this.context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    public synchronized void start() {
        if (active) return;
        active = true;
        final long myGen = ++sessionGen;
        worker = new Thread(() -> connectionLoop(myGen), "AutoConnector");
        worker.setDaemon(true);
        worker.start();
    }

    public synchronized void stop() {
        active = false;
        sessionGen++;
        if (client != null) {
            client.close();
            client = null;
        }
        if (worker != null) {
            worker.interrupt();
            worker = null;
        }
    }

    public void reconnectNow() {
        forceRediscover = true;
        if (client != null) client.close();
    }

    public String getManualIp() {
        return prefs.getString(KEY_MANUAL_IP, "");
    }

    public void setManualIp(String ip) {
        prefs.edit().putString(KEY_MANUAL_IP, ip == null ? "" : ip.trim()).apply();
        reconnectNow();
    }

    public boolean sendJson(JSONObject obj) {
        WsClient c = client;
        return c != null && c.isConnected() && c.sendText(obj.toString());
    }

    private void connectionLoop(long myGen) {
        while (active && sessionGen == myGen) {
            forceRediscover = false;
            callback.onStateChanged("Searching PC (USB / Wi-Fi)...", false, "offline");

            List<Candidate> candidates = gatherCandidates();
            boolean connectedOnce = false;

            for (Candidate cand : candidates) {
                if (!active || sessionGen != myGen || forceRediscover) break;
                final Object lock = new Object();
                final boolean[] opened = {false};
                final boolean[] closed = {false};

                callback.onStateChanged("Trying " + cand.label + "...", false, cand.transport);
                WsClient ws = new WsClient(cand.host, cand.port, "/ws", new WsClient.Listener() {
                    @Override
                    public void onOpen() {
                        if (!active || sessionGen != myGen) return;
                        synchronized (lock) {
                            opened[0] = true;
                            lock.notifyAll();
                        }
                        if (!"127.0.0.1".equals(cand.host)) {
                            prefs.edit().putString(KEY_LAST_IP, cand.host).apply();
                        }
                        callback.onStateChanged(cand.label, true, cand.transport);
                    }

                    @Override
                    public void onMessage(String text) {
                        if (active && sessionGen == myGen) {
                            callback.onMessage(text);
                        }
                    }

                    @Override
                    public void onClosed(String reason) {
                        synchronized (lock) {
                            closed[0] = true;
                            lock.notifyAll();
                        }
                    }
                });
                client = ws;
                ws.connectAsync(cand.timeoutMs);

                synchronized (lock) {
                    while (active && sessionGen == myGen && !opened[0] && !closed[0]) {
                        try {
                            lock.wait(100);
                        } catch (InterruptedException ignored) {}
                    }
                    if (opened[0]) {
                        connectedOnce = true;
                        while (active && sessionGen == myGen && !closed[0] && !forceRediscover) {
                            try {
                                lock.wait(250);
                            } catch (InterruptedException ignored) {}
                        }
                    }
                }
                ws.close();
                if (connectedOnce) break;
            }

            if (active && sessionGen == myGen && !forceRediscover) {
                try {
                    Thread.sleep(connectedOnce ? 600 : 1000);
                } catch (InterruptedException ignored) {}
            }
        }
    }

    private List<Candidate> gatherCandidates() {
        List<Candidate> out = new ArrayList<>();
        // 1. USB adb reverse always gets priority (lowest latency).
        out.add(new Candidate("127.0.0.1", HTTP_PORT, "USB (ADB)", "usb", 350));

        // 2. Manual IP if user explicitly configured one.
        String manual = getManualIp();
        if (!TextUtils.isEmpty(manual)) {
            out.add(new Candidate(manual, HTTP_PORT, "Wi-Fi (" + manual + ")", "wifi", 700));
        }

        // 3. Automatic UDP discovery across local Wi-Fi subnet.
        Set<String> discovered = discoverViaUdp();
        for (String ip : discovered) {
            out.add(new Candidate(ip, HTTP_PORT, "Wi-Fi (" + ip + ")", "wifi", 800));
        }

        // 4. Cached last successful PC IP.
        String lastIp = prefs.getString(KEY_LAST_IP, "");
        if (!TextUtils.isEmpty(lastIp) && !discovered.contains(lastIp) && !lastIp.equals(manual)) {
            out.add(new Candidate(lastIp, HTTP_PORT, "Wi-Fi (" + lastIp + ")", "wifi", 700));
        }
        return out;
    }

    private Set<String> discoverViaUdp() {
        Set<String> found = new LinkedHashSet<>();
        DatagramSocket sock = null;
        WifiManager.MulticastLock mlock = null;
        try {
            WifiManager wm = (WifiManager) context.getSystemService(Context.WIFI_SERVICE);
            if (wm != null) {
                mlock = wm.createMulticastLock("a8_discover");
                mlock.setReferenceCounted(false);
                mlock.acquire();
            }
            sock = new DatagramSocket();
            sock.setBroadcast(true);
            sock.setSoTimeout(450);

            byte[] query = "ASPHALT8_DISCOVER".getBytes(StandardCharsets.US_ASCII);
            List<InetAddress> targets = new ArrayList<>();
            targets.add(InetAddress.getByName("255.255.255.255"));

            Enumeration<NetworkInterface> ifaces = NetworkInterface.getNetworkInterfaces();
            while (ifaces != null && ifaces.hasMoreElements()) {
                NetworkInterface ni = ifaces.nextElement();
                if (!ni.isUp() || ni.isLoopback()) continue;
                for (InterfaceAddress ia : ni.getInterfaceAddresses()) {
                    if (ia.getBroadcast() != null) {
                        targets.add(ia.getBroadcast());
                    }
                }
            }

            for (InetAddress addr : targets) {
                try {
                    sock.send(new DatagramPacket(query, query.length, addr, DISCOVERY_PORT));
                } catch (Exception ignored) {}
            }

            long deadline = System.currentTimeMillis() + 500;
            byte[] buf = new byte[2048];
            while (System.currentTimeMillis() < deadline) {
                DatagramPacket resp = new DatagramPacket(buf, buf.length);
                sock.receive(resp);
                String text = new String(resp.getData(), 0, resp.getLength(), StandardCharsets.UTF_8);
                JSONObject json = new JSONObject(text);
                if (!"asphalt8_controller".equals(json.optString("service"))) continue;
                String senderIp = resp.getAddress() != null ? resp.getAddress().getHostAddress() : null;
                if (senderIp != null && !senderIp.startsWith("127.")) {
                    found.add(senderIp);
                }
                JSONArray ips = json.optJSONArray("ips");
                if (ips != null) {
                    for (int i = 0; i < ips.length(); i++) {
                        String ip = ips.optString(i);
                        if (!TextUtils.isEmpty(ip)) found.add(ip);
                    }
                }
            }
        } catch (Exception ignored) {
        } finally {
            if (sock != null) sock.close();
            if (mlock != null && mlock.isHeld()) {
                try { mlock.release(); } catch (Exception ignored) {}
            }
        }
        return found;
    }

    private static final class Candidate {
        final String host;
        final int port;
        final String label;
        final String transport;
        final int timeoutMs;

        Candidate(String host, int port, String label, String transport, int timeoutMs) {
            this.host = host;
            this.port = port;
            this.label = label;
            this.transport = transport;
            this.timeoutMs = timeoutMs;
        }
    }
}
