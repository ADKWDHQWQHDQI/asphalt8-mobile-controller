package com.asphalt8.controller;

import java.io.BufferedInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.util.Base64;
import java.util.concurrent.LinkedBlockingQueue;

/**
 * Minimal RFC 6455 WebSocket client over plain TCP socket (supports ws:// LAN & USB).
 */
public final class WsClient {
    public interface Listener {
        void onOpen();
        void onMessage(String text);
        void onClosed(String reason);
    }

    private final String host;
    private final int port;
    private final String path;
    private final Listener listener;
    private final SecureRandom rng = new SecureRandom();
    private final Object writeLock = new Object();
    private final LinkedBlockingQueue<String> sendQueue = new LinkedBlockingQueue<>(8);

    private volatile boolean running = false;
    private Socket socket;
    private OutputStream out;
    private Thread writerThread;

    public WsClient(String host, int port, String path, Listener listener) {
        this.host = host;
        this.port = port;
        this.path = path;
        this.listener = listener;
    }

    public boolean isConnected() {
        return running && socket != null && !socket.isClosed();
    }

    public void connectAsync(int timeoutMs) {
        Thread t = new Thread(() -> runLoop(timeoutMs), "WsClient");
        t.setDaemon(true);
        t.start();
    }

    public void close() {
        running = false;
        sendQueue.clear();
        if (writerThread != null) writerThread.interrupt();
        try {
            if (socket != null) socket.close();
        } catch (IOException ignored) {}
    }

    public boolean sendText(String text) {
        if (!isConnected()) return false;
        // Keep queue fresh: drop oldest queued input frame if network stalls briefly.
        while (!sendQueue.offer(text)) {
            sendQueue.poll();
        }
        return true;
    }

    private void sendFrame(int firstByte, byte[] payload) throws IOException {
        byte[] mask = new byte[4];
        rng.nextBytes(mask);
        ByteArrayOutputStream frame = new ByteArrayOutputStream(10 + payload.length);
        frame.write(firstByte);
        int len = payload.length;
        if (len <= 125) {
            frame.write(0x80 | len);
        } else if (len <= 65535) {
            frame.write(0x80 | 126);
            frame.write((len >> 8) & 0xFF);
            frame.write(len & 0xFF);
        } else {
            frame.write(0x80 | 127);
            for (int i = 7; i >= 0; i--) {
                frame.write((int) (((long) len >> (8 * i)) & 0xFF));
            }
        }
        frame.write(mask);
        for (int i = 0; i < len; i++) {
            frame.write(payload[i] ^ mask[i & 3]);
        }
        synchronized (writeLock) {
            if (out == null) throw new IOException("Closed");
            out.write(frame.toByteArray());
            out.flush();
        }
    }

    private void runLoop(int timeoutMs) {
        String closeReason = "Disconnected";
        try {
            socket = new Socket();
            socket.setTcpNoDelay(true);
            socket.connect(new InetSocketAddress(host, port), timeoutMs);
            socket.setSoTimeout(0);

            out = socket.getOutputStream();
            BufferedInputStream in = new BufferedInputStream(socket.getInputStream());

            byte[] nonce = new byte[16];
            rng.nextBytes(nonce);
            String key = Base64.getEncoder().encodeToString(nonce);
            String req = "GET " + path + " HTTP/1.1\r\n"
                    + "Host: " + host + ":" + port + "\r\n"
                    + "Upgrade: websocket\r\n"
                    + "Connection: Upgrade\r\n"
                    + "Sec-WebSocket-Key: " + key + "\r\n"
                    + "Sec-WebSocket-Version: 13\r\n\r\n";
            out.write(req.getBytes(StandardCharsets.US_ASCII));
            out.flush();

            String statusLine = readHeaderBlock(in);
            if (!statusLine.contains("101")) {
                throw new IOException("Handshake rejected: " + statusLine);
            }

            running = true;
            writerThread = new Thread(this::writerLoop, "WsWriter");
            writerThread.setDaemon(true);
            writerThread.start();
            listener.onOpen();

            while (running) {
                int b1 = in.read();
                int b2 = in.read();
                if (b1 < 0 || b2 < 0) break;

                int opcode = b1 & 0x0F;
                boolean masked = (b2 & 0x80) != 0;
                long payloadLen = b2 & 0x7F;
                if (payloadLen == 126) {
                    payloadLen = ((in.read() & 0xFF) << 8) | (in.read() & 0xFF);
                } else if (payloadLen == 127) {
                    payloadLen = 0;
                    for (int i = 0; i < 8; i++) {
                        payloadLen = (payloadLen << 8) | (in.read() & 0xFF);
                    }
                }
                byte[] maskKey = new byte[4];
                if (masked) readFully(in, maskKey);
                byte[] data = new byte[(int) payloadLen];
                readFully(in, data);
                if (masked) {
                    for (int i = 0; i < data.length; i++) {
                        data[i] ^= maskKey[i & 3];
                    }
                }

                if (opcode == 0x8) {
                    closeReason = "Server closed";
                    break;
                } else if (opcode == 0x9) {
                    sendFrame(0x8A, data); // Pong
                } else if (opcode == 0x1 || opcode == 0x0) {
                    listener.onMessage(new String(data, StandardCharsets.UTF_8));
                }
            }
        } catch (Exception e) {
            closeReason = e.getMessage() != null ? e.getMessage() : "Connection failed";
        } finally {
            close();
            listener.onClosed(closeReason);
        }
    }

    private void writerLoop() {
        while (running) {
            try {
                String msg = sendQueue.take();
                byte[] payload = msg.getBytes(StandardCharsets.UTF_8);
                sendFrame(0x81, payload);
            } catch (InterruptedException ignored) {
                if (!running) break;
            } catch (IOException e) {
                close();
                break;
            }
        }
    }

    private static String readHeaderBlock(InputStream in) throws IOException {
        StringBuilder sb = new StringBuilder();
        int prev = 0;
        int matched = 0;
        int ch;
        while ((ch = in.read()) != -1) {
            sb.append((char) ch);
            if ((matched == 0 || matched == 2) && ch == '\r') matched++;
            else if ((matched == 1 || matched == 3) && ch == '\n') matched++;
            else matched = (ch == '\r') ? 1 : 0;
            if (matched == 4) break;
            if (sb.length() > 8192) throw new IOException("Header too large");
            prev = ch;
        }
        String block = sb.toString();
        int cr = block.indexOf('\r');
        return cr > 0 ? block.substring(0, cr) : block;
    }

    private static void readFully(InputStream in, byte[] buf) throws IOException {
        int off = 0;
        while (off < buf.length) {
            int n = in.read(buf, off, buf.length - off);
            if (n < 0) throw new IOException("Unexpected EOF");
            off += n;
        }
    }
}
