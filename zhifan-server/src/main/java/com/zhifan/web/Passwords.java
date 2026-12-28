package com.zhifan.web;

import static com.zhifan.web.Web.*;
import static java.nio.charset.StandardCharsets.UTF_8;

import java.security.*;
import java.util.HexFormat;
import java.util.concurrent.Semaphore;
import javax.crypto.SecretKeyFactory;
import javax.crypto.spec.PBEKeySpec;
import org.bouncycastle.crypto.generators.SCrypt;

// Werkzeug-compatible encoding keeps both old accounts and rollback working.
final class Passwords {
  private static final Semaphore limit = new Semaphore(1, true);

  private static String derive(String method, String salt, String password) {
    String[] m = method.split(":");
    try {
      check(limit.tryAcquire(2, java.util.concurrent.TimeUnit.SECONDS), 429, "登录繁忙，请重试。");
    } catch (InterruptedException interrupted) {
      Thread.currentThread().interrupt();
      throw new IllegalStateException(interrupted);
    }
    try {
      byte[] hash;
      if (method.equals("scrypt:32768:8:1")) {
        hash = SCrypt.generate(password.getBytes(UTF_8), salt.getBytes(UTF_8), 32768, 8, 1, 64);
      } else if (method.matches("pbkdf2:sha256:[0-9]{5,7}")) {
        hash =
            SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256")
                .generateSecret(
                    new PBEKeySpec(
                        password.toCharArray(), salt.getBytes(UTF_8), Integer.parseInt(m[2]), 256))
                .getEncoded();
      } else throw new IllegalArgumentException();
      return HexFormat.of().formatHex(hash);
    } catch (GeneralSecurityException e) {
      throw new IllegalStateException(e);
    } finally {
      limit.release();
    }
  }

  static boolean verify(String password, String saved) {
    String[] parts = saved.split("\\$", -1);
    try {
      return parts.length == 3 && equal(derive(parts[0], parts[1], password), parts[2]);
    } catch (IllegalArgumentException e) {
      return false;
    }
  }

  static String encode(String password) {
    String salt = id(), method = "pbkdf2:sha256:1000000";
    return method + "$" + salt + "$" + derive(method, salt, password);
  }
}
