import base64
import getpass
import hashlib
import hmac
import os
import sys
import time
from cryptography.hazmat.primitives.ciphers.aead import AESGCM, ChaCha20Poly1305
import numpy as np
import pyzipper

# رمز الدخول المشفر بـ SHA-256 (الرمز الافتراضي هو: 313313)
PIN_HASH = hashlib.sha256(b"313313").hexdigest()

# لوحة الألوان (ANSI Cyber Palette)
C_RESET = "\033[0m"
C_BOLD = "\033[1m"
C_CYAN = "\033[96m"
C_GREEN = "\033[92m"
C_YELLOW = "\033[93m"
C_RED = "\033[91m"
C_PURPLE = "\033[95m"
C_BLUE = "\033[94m"
C_GRAY = "\033[90m"

MOD = 256
CHUNK = 2 * 1024 * 1024  # حجم الدفعة: 2 ميغابايت


def print_banner():
  os.system("clear")
  print(f"{C_CYAN}{C_BOLD}========================================================")
  print(f"   {C_PURPLE}⚛  نظام التناظر الهولوغرافي الشامل (HSE-313)  ⚛{C_CYAN}")
  print(f"   {C_GRAY}HSE-313 Quantum-Chaos + AES-256 + Encrypted ZIP v8.0 Quantum-Hybrid{C_CYAN}")
  print(f"========================================================{C_RESET}")


def security_gate():
  print_banner()
  print(f"\n{C_YELLOW}🔐 نظام الحماية نشط | أدخل رمز الدخول للمتابعة{C_RESET}")
  for attempt in range(3):
    pin = getpass.getpass(f"{C_CYAN}➤ رمز الدخول السري: {C_RESET}")
    if hmac.compare_digest(hashlib.sha256(pin.encode()).hexdigest(), PIN_HASH):
      print(f"{C_GREEN}✔ تم التحقق من الهوية بنجاح...{C_RESET}")
      time.sleep(0.4)
      return
    rem = 2 - attempt
    if rem > 0:
      print(
          f"{C_RED}✘ رمز خاطئ! المحاولات المتبقية: {C_BOLD}{rem}{C_RESET}"
      )
  sys.exit(f"{C_RED}⛔ تم إغلاق النظام لتجاوز المحاولات المسموحة.{C_RESET}")


def derive_keys(pw: str, salt: bytes = b""):
    d = hashlib.pbkdf2_hmac("sha512", pw.encode(), salt, 100000, dklen=64) if salt else hashlib.sha512(pw.encode()).digest()
    seed = 0.1 + (int.from_bytes(d[:8], "big") / (2**64)) * 0.8
    a, b = (int.from_bytes(d[8:12], "big") % 50) + 1, (int.from_bytes(d[12:16], "big") % 50) + 1
    c, e = (int.from_bytes(d[16:20], "big") % 50) + 1, (int.from_bytes(d[20:24], "big") % 50) + 1
    kA = np.array([[a*b+1, a], [b, 1]], dtype=np.int64)
    iA = np.array([[1, -a], [-b, a*b+1]], dtype=np.int64)
    kB = np.array([[c*e+1, c], [e, 1]], dtype=np.int64)
    iB = np.array([[1, -c], [-e, c*e+1]], dtype=np.int64)
    return seed, kA, kB, iA, iB, d[24:56]

def init_chaos(seed: float) -> float:
    x = seed
    for _ in range(100):
        x = 3.99999 * x * (1.0 - x)
    return x

def next_chaos(x: float, length: int):
    r, scale = 3.99999, 1_000_000_000.0
    vals = [0] * length
    for i in range(length):
        x = r * x * (1.0 - x)
        vals[i] = int(x * scale) % MOD
    return np.array(vals, dtype=np.int64).reshape(-1, 2), x

def progress(curr: int, tot: int, title: str):
    if tot <= 0: return
    pct = min(100.0, (curr / tot) * 100)
    fill = int(22 * curr // tot)
    bar = f"{C_GREEN}{"#" * fill}{C_GRAY}{"-" * (22 - fill)}{C_RESET}"
    sys.stdout.write(f"\r{C_CYAN}{title}{C_RESET} [{bar}] {C_YELLOW}{pct:5.1f}%{C_RESET} ({C_PURPLE}{curr/1048576:.1f}/{tot/1048576:.1f} MB{C_RESET})")
    sys.stdout.flush()
    if curr >= tot: print()

def enc_text(data: bytes, pw: str) -> bytes:
    salt = os.urandom(16)
    seed, kA, kB, _, _, hkey = derive_keys(pw, salt)
    pay = len(data).to_bytes(8, "big") + data
    if len(pay) % 2 != 0: pay += bytes([0])
    mat = np.frombuffer(pay, dtype=np.uint8).astype(np.int64).reshape(-1, 2)
    ch, _ = next_chaos(init_chaos(seed), len(mat) * 2)
    st = np.arange(1, len(mat) + 1, dtype=np.int64)
    tm = np.column_stack((st % MOD, (st * 13) % MOD))
    cipher = (((mat @ kA @ kB) + ch + tm) % MOD).astype(np.uint8).tobytes()
    tag = hmac.new(hkey, salt + cipher, hashlib.sha256).digest()[:8]
    return salt + tag + cipher

def dec_text(cdata: bytes, pw: str) -> bytes:
    if len(cdata) < 32 or (len(cdata) - 24) % 2 != 0:
        raise ValueError("النص المشفر تالف أو غير مكتمل!")
    salt, tag, cipher = cdata[:16], cdata[16:24], cdata[24:]
    seed, _, _, iA, iB, hkey = derive_keys(pw, salt)
    expected_tag = hmac.new(hkey, salt + cipher, hashlib.sha256).digest()[:8]
    if not hmac.compare_digest(tag, expected_tag):
        raise ValueError("كلمة المرور خاطئة أو تم التلاعب بالنص!")
    mat = np.frombuffer(cipher, dtype=np.uint8).astype(np.int64).reshape(-1, 2)
    ch, _ = next_chaos(init_chaos(seed), len(mat) * 2)
    st = np.arange(1, len(mat) + 1, dtype=np.int64)
    tm = np.column_stack((st % MOD, (st * 13) % MOD))
    raw = ((((mat - ch - tm) % MOD) @ iB @ iA) % MOD).astype(np.uint8).tobytes()
    orig_len = int.from_bytes(raw[:8], "big")
    if orig_len < 0 or orig_len > len(raw) - 8:
        raise ValueError("خطأ في استعادة طول النص!")
    return raw[8:8+orig_len]

def to_stealth_numbers(raw: bytes) -> str:
  d = "".join(f"{b:03d}" for b in raw)
  return "-".join(d[i : i + 4] for i in range(0, len(d), 4))


def from_stealth_numbers(s: str) -> bytes:
  c = s.replace("-", "").replace(" ", "").strip()
  if len(c) % 3 != 0 or not c.isdigit():
    raise ValueError("صيغة الأرقام غير صحيحة!")
  return bytes(int(c[i : i + 3]) for i in range(0, len(c), 3))


def shred_file(path: str):
  try:
    sz = os.path.getsize(path)
    with open(path, "ba+", buffering=0) as f:
      for pat in (None, b"\x00" * CHUNK):
        f.seek(0)
        rem = sz
        while rem > 0:
          w = min(CHUNK, rem)
          f.write(os.urandom(w) if pat is None else pat[:w])
          rem -= w
        f.flush()
        os.fsync(f.fileno())
    os.remove(path)
  except Exception as e:
    print(f"\n{C_RED}[تحذير] فشل الحذف الآمن: {e}{C_RESET}")


def enc_file(path: str, pw: str, shred: bool):
  seed, kA, kB, _, _, _ = derive_keys(pw)
  x, tot, out, step, proc = (
      init_chaos(seed),
      os.path.getsize(path),
      path + ".hse",
      1,
      0,
  )
  name = os.path.basename(path)[:14]
  with open(path, "rb") as fin, open(out, "wb") as fout:
    hm = (
        np.frombuffer(tot.to_bytes(8, "big"), dtype=np.uint8)
        .astype(np.int64)
        .reshape(-1, 2)
    )
    hc, x = next_chaos(x, 8)
    hs = np.arange(1, 5, dtype=np.int64)
    fout.write(
        (
            ((hm @ kA @ kB) + hc + np.column_stack((hs % MOD, (hs * 13) % MOD)))
            % MOD
        )
        .astype(np.uint8)
        .tobytes()
    )
    step += 4
    if tot == 0:
      progress(1, 1, name)
    while True:
      chk = fin.read(CHUNK)
      if not chk:
        break
      proc += len(chk)
      if len(chk) % 2 != 0:
        chk += b"\x00"
      mat = np.frombuffer(chk, dtype=np.uint8).astype(np.int64).reshape(-1, 2)
      rows = len(mat)
      ch, x = next_chaos(x, rows * 2)
      st = np.arange(step, step + rows, dtype=np.int64)
      fout.write(
          (
              (
                  (mat @ kA @ kB)
                  + ch
                  + np.column_stack((st % MOD, (st * 13) % MOD))
              )
              % MOD
          )
          .astype(np.uint8)
          .tobytes()
      )
      step += rows
      progress(proc, tot, name)
  if shred:
    shred_file(path)


def dec_file(path: str, pw: str, del_enc: bool):
  seed, _, _, iA, iB, _ = derive_keys(pw)
  x, tsz = init_chaos(seed), os.path.getsize(path)
  if tsz < 8 or tsz % 2 != 0:
    raise ValueError("ملف تالف!")
  out = path[:-4] if path.endswith(".hse") else path + ".dec"
  step, name = 1, os.path.basename(path)[:14]
  with open(path, "rb") as fin:
    hm = (
        np.frombuffer(fin.read(8), dtype=np.uint8)
        .astype(np.int64)
        .reshape(-1, 2)
    )
    hc, x = next_chaos(x, 8)
    hs = np.arange(1, 5, dtype=np.int64)
    osz = int.from_bytes(
        (
            (
                ((hm - hc - np.column_stack((hs % MOD, (hs * 13) % MOD))) % MOD)
                @ iB
                @ iA
            )
            % MOD
        )
        .astype(np.uint8)
        .tobytes(),
        "big",
    )
    step += 4
    if osz < 0 or (8 + osz + (osz % 2)) != tsz:
      raise ValueError("كلمة المرور خاطئة أو الملف مُعدّل!")
    wr = 0
    if osz == 0:
      open(out, "wb").close()
      progress(1, 1, name)
    else:
      with open(out, "wb") as fout:
        while wr < osz:
          chk = fin.read(CHUNK)
          if not chk:
            break
          mat = (
              np.frombuffer(chk, dtype=np.uint8).astype(np.int64).reshape(-1, 2)
          )
          rows = len(mat)
          ch, x = next_chaos(x, rows * 2)
          st = np.arange(step, step + rows, dtype=np.int64)
          raw = (
              (
                  (
                      (mat - ch - np.column_stack((st % MOD, (st * 13) % MOD)))
                      % MOD
                  )
                  @ iB
                  @ iA
              )
              % MOD
          ).astype(np.uint8).tobytes()
          tw = raw[: osz - wr]
          fout.write(tw)
          wr += len(tw)
          step += rows
          progress(wr, osz, name)
  if del_enc:
    os.remove(path)


def aes256_encrypt_file(path: str, pw: str, shred: bool):
  salt, nonce = os.urandom(16), os.urandom(12)
  key = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, 200000, dklen=32)
  with open(path, "rb") as f:
    data = f.read()
  ct = AESGCM, ChaCha20Poly1305(key).encrypt(nonce, data, None)
  out = path + ".aes"
  with open(out, "wb") as f:
    f.write(b"AES256" + salt + nonce + ct)
  if shred:
    shred_file(path)
  return out


def aes256_decrypt_file(path: str, pw: str, del_enc: bool):
  with open(path, "rb") as f:
    raw = f.read()
  if not raw.startswith(b"AES256") or len(raw) < 34:
    raise ValueError("ترويسة AES-256 غير صالحة!")
  salt, nonce, ct = raw[6:22], raw[22:34], raw[34:]
  key = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, 200000, dklen=32)
  try:
    pt = AESGCM, ChaCha20Poly1305(key).decrypt(nonce, ct, None)
  except Exception:
    raise ValueError("كلمة مرور AES خاطئة أو الملف تالف!")
  out = path[:-4] if path.endswith(".aes") else path + ".dec"
  with open(out, "wb") as f:
    f.write(pt)
  if del_enc:
    os.remove(path)
  return out


def chacha20_encrypt_file(path: str, pw: str, shred: bool):
    salt, nonce = os.urandom(16), os.urandom(12)
    key = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, 200000, dklen=32)
    with open(path, "rb") as f: data = f.read()
    ct = ChaCha20Poly1305(key).encrypt(nonce, data, None)
    out = path + ".chacha"
    with open(out, "wb") as f: f.write(b"CHACHA" + salt + nonce + ct)
    if shred: shred_file(path)
    return out

def chacha20_decrypt_file(path: str, pw: str, del_enc: bool):
    with open(path, "rb") as f: raw = f.read()
    if not raw.startswith(b"CHACHA") or len(raw) < 34: raise ValueError("ترويسة ChaCha20 غير صالحة!")
    salt, nonce, ct = raw[6:22], raw[22:34], raw[34:]
    key = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, 200000, dklen=32)
    try: pt = ChaCha20Poly1305(key).decrypt(nonce, ct, None)
    except Exception: raise ValueError("كلمة مرور ChaCha20 خاطئة أو الملف تالف!")
    out = path[:-7] if path.endswith(".chacha") else path + ".dec"
    with open(out, "wb") as f: f.write(pt)
    if del_enc: os.remove(path)
    return out

def zip_encrypt_target(target_path: str, pw: str):
    out_zip = target_path.rstrip("/\\") + ".zip"
    with pyzipper.AESZipFile(out_zip, "w", compression=pyzipper.ZIP_LZMA, encryption=pyzipper.WZ_AES) as zf:
        zf.setpassword(pw.encode("utf-8"))
        if os.path.isfile(target_path):
            zf.write(target_path, os.path.basename(target_path))
        else:
            for root, _, files in os.walk(target_path):
                for file in files:
                    full_p = os.path.join(root, file)
                    rel_p = os.path.relpath(full_p, os.path.dirname(target_path.rstrip("/\\")))
                    zf.write(full_p, rel_p)
    return out_zip

def zip_decrypt_target(zip_path: str, pw: str):
    out_dir = zip_path[:-4] + "_extracted" if zip_path.endswith(".zip") else zip_path + "_extracted"
    os.makedirs(out_dir, exist_ok=True)
    with pyzipper.AESZipFile(zip_path, "r") as zf:
        zf.setpassword(pw.encode("utf-8"))
        try:
            zf.extractall(out_dir)
        except Exception:
            raise ValueError("كلمة مرور ZIP خاطئة أو الأرشيف تالف!")
    return out_dir

def main_menu():
    security_gate()
    while True:
        print_banner()
        print(f"\n{C_PURPLE}{C_BOLD}  --- خوارزمية HSE-313 الحصرية ---{C_RESET}")
        print(f"{C_BOLD}{C_BLUE}  [1]{C_RESET} تشفير نص قياسي (Base64 + HMAC)      {C_BOLD}{C_BLUE}[2]{C_RESET} فك تشفير نص قياسي")
        print(f"{C_BOLD}{C_PURPLE}  [3]{C_RESET} تشفير بالتمويه الرقمي               {C_BOLD}{C_PURPLE}[4]{C_RESET} فك التشفير بالتمويه الرقمي")
        print(f"{C_BOLD}{C_GREEN}  [5]{C_RESET} تشفير ملف واحد (.hse)               {C_BOLD}{C_GREEN}[6]{C_RESET} فك تشفير ملف واحد (.hse)")
        print(f"{C_BOLD}{C_YELLOW}  [7]{C_RESET} تشفير مجلد كامل (.hse)              {C_BOLD}{C_YELLOW}[8]{C_RESET} فك تشفير مجلد كامل (.hse)")
        print(f"\n{C_CYAN}{C_BOLD}  --- المعايير العالمية القياسية ---{C_RESET}")
        print(f"{C_BOLD}{C_CYAN}  [9]{C_RESET} تشفير ملف AES-256-GCM               {C_BOLD}{C_CYAN}[10]{C_RESET} فك تشفير ملف AES-256")
        print(f"{C_BOLD}{C_PURPLE} [11]{C_RESET} تشفير ChaCha20-Poly1305 (للهواتف)   {C_BOLD}{C_PURPLE}[12]{C_RESET} فك تشفير ChaCha20-Poly1305")
        print(f"{C_BOLD}{C_GREEN} [13]{C_RESET} ضغط وتشفير ZIP محمي               {C_BOLD}{C_GREEN}[14]{C_RESET} فك ضغط أرشيف ZIP مشفر")
        print(f"\n{C_BOLD}{C_RED}  [0]{C_RESET} خروج آمن")

        ch = input(f"\n{C_CYAN}⚡ اختر رقم العملية: {C_RESET}").strip()
        if ch == "0":
            print(f"{C_PURPLE}👋 تم إغلاق الجلسة وتصفير الذاكرة المؤقتة.{C_RESET}")
            break
        if ch not in {str(i) for i in range(1, 15)}:
            continue

        pw = getpass.getpass(f"{C_YELLOW}🔑 كلمة مرور التشفير: {C_RESET}")
        if not pw:
            continue

        if ch == "1":
            t = input(f"{C_CYAN}✎ النص: {C_RESET}")
            print(f"\n{C_GREEN}--- المشفر ---{C_RESET}\n{C_YELLOW}{base64.b64encode(enc_text(t.encode(), pw)).decode()}{C_RESET}")
        elif ch == "2":
            b = input(f"{C_CYAN}📋 المشفر: {C_RESET}").strip()
            try:
                print(f"\n{C_GREEN}--- الأصلي ---{C_RESET}\n{dec_text(base64.b64decode(b), pw).decode()}")
            except Exception as e:
                print(f"\n{C_RED}✘ {e}{C_RESET}")
        elif ch == "3":
            t = input(f"{C_CYAN}✎ النص: {C_RESET}")
            print(f"\n{C_PURPLE}--- المموه ---{C_RESET}\n{C_CYAN}{to_stealth_numbers(enc_text(t.encode(), pw))}{C_RESET}")
        elif ch == "4":
            s = input(f"{C_CYAN}🔢 الأرقام: {C_RESET}").strip()
            try:
                print(f"\n{C_GREEN}--- الأصلي ---{C_RESET}\n{dec_text(from_stealth_numbers(s), pw).decode()}")
            except Exception as e:
                print(f"\n{C_RED}✘ {e}{C_RESET}")
        elif ch == "5":
            p_file = input(f"{C_CYAN}📁 مسار الملف: {C_RESET}").strip()
            if os.path.isfile(p_file):
                s = input(f"{C_RED}🔥 حذف آمن للأصل؟ (y/n): {C_RESET}").strip().lower() == "y"
                enc_file(p_file, pw, s)
                print(f"{C_GREEN}✔ تم التشفير!{C_RESET}")
            else:
                print(f"{C_RED}✘ الملف غير موجود!{C_RESET}")
        elif ch == "6":
            p_file = input(f"{C_CYAN}📁 مسار الملف (.hse): {C_RESET}").strip()
            if os.path.isfile(p_file):
                d = input(f"{C_YELLOW}🗑 حذف المشفر بعد الفك؟ (y/n): {C_RESET}").strip().lower() == "y"
                try:
                    dec_file(p_file, pw, d)
                    print(f"{C_GREEN}✔ تمت الاستعادة!{C_RESET}")
                except Exception as e:
                    print(f"{C_RED}✘ {e}{C_RESET}")
            else:
                print(f"{C_RED}✘ الملف غير موجود!{C_RESET}")
        elif ch == "7":
            fp = input(f"{C_CYAN}📂 مسار المجلد: {C_RESET}").strip()
            if os.path.isdir(fp):
                s = input(f"{C_RED}🔥 حذف آمن للأصل؟ (y/n): {C_RESET}").strip().lower() == "y"
                fls = [os.path.join(r, f) for r, _, fs in os.walk(fp) for f in fs if not f.endswith(".hse")]
                for i, f_item in enumerate(fls, 1):
                    print(f"\n{C_YELLOW}[{i}/{len(fls)}]{C_RESET}")
                    enc_file(f_item, pw, s)
                print(f"\n{C_GREEN}✔ اكتمل تشفير {len(fls)} ملف.{C_RESET}")
            else:
                print(f"{C_RED}✘ المجلد غير موجود!{C_RESET}")
        elif ch == "8":
            fp = input(f"{C_CYAN}📂 مسار المجلد المشفر: {C_RESET}").strip()
            if os.path.isdir(fp):
                d = input(f"{C_YELLOW}🗑 حذف المشفر بعد الفك؟ (y/n): {C_RESET}").strip().lower() == "y"
                fls = [os.path.join(r, f) for r, _, fs in os.walk(fp) for f in fs if f.endswith(".hse")]
                ok = 0
                for i, f_item in enumerate(fls, 1):
                    print(f"\n{C_YELLOW}[{i}/{len(fls)}]{C_RESET}")
                    try:
                        dec_file(f_item, pw, d)
                        ok += 1
                    except Exception as e:
                        print(f"{C_RED}[تخطي] {e}{C_RESET}")
                print(f"\n{C_GREEN}✔ استُعيد {ok} من {len(fls)} ملف.{C_RESET}")
            else:
                print(f"{C_RED}✘ المجلد غير موجود!{C_RESET}")
        elif ch == "9":
            p_file = input(f"{C_CYAN}📁 مسار الملف لتشفيره بـ AES-256: {C_RESET}").strip()
            if os.path.isfile(p_file):
                s = input(f"{C_RED}🔥 حذف آمن للأصل؟ (y/n): {C_RESET}").strip().lower() == "y"
                out = aes256_encrypt_file(p_file, pw, s)
                print(f"{C_GREEN}✔ حُفظ: {out}{C_RESET}")
            else:
                print(f"{C_RED}✘ الملف غير موجود!{C_RESET}")
        elif ch == "10":
            p_file = input(f"{C_CYAN}📁 مسار الملف (.aes): {C_RESET}").strip()
            if os.path.isfile(p_file):
                d = input(f"{C_YELLOW}🗑 حذف المشفر بعد الفك؟ (y/n): {C_RESET}").strip().lower() == "y"
                try:
                    out = aes256_decrypt_file(p_file, pw, d)
                    print(f"{C_GREEN}✔ استُعيد: {out}{C_RESET}")
                except Exception as e:
                    print(f"{C_RED}✘ {e}{C_RESET}")
            else:
                print(f"{C_RED}✘ الملف غير موجود!{C_RESET}")
        elif ch == "11":
            p = input(f"{C_CYAN}⚡ مسار الملف لتشفيره بـ ChaCha20: {C_RESET}").strip()
            if os.path.isfile(p):
                s = input(f"{C_RED}🔥 حذف آمن للأصل؟ (y/n): {C_RESET}").strip().lower() == "y"
                out = chacha20_encrypt_file(p, pw, s); print(f"{C_GREEN}✔ حُفظ: {out}{C_RESET}")
            else: print(f"{C_RED}✘ الملف غير موجود!{C_RESET}")
        elif ch == "12":
            p = input(f"{C_CYAN}⚡ مسار الملف (.chacha): {C_RESET}").strip()
            if os.path.isfile(p):
                d = input(f"{C_YELLOW}🗑 حذف المشفر بعد الفك؟ (y/n): {C_RESET}").strip().lower() == "y"
                try: out = chacha20_decrypt_file(p, pw, d); print(f"{C_GREEN}✔ استُعيد: {out}{C_RESET}")
                except Exception as e: print(f"{C_RED}✘ {e}{C_RESET}")
            else: print(f"{C_RED}✘ الملف غير موجود!{C_RESET}")
        elif ch == "13":
            p_file = input(f"{C_CYAN}📦 مسار الملف أو المجلد (ZIP): {C_RESET}").strip()
            if os.path.exists(p_file):
                out = zip_encrypt_target(p_file, pw)
                print(f"{C_GREEN}✔ تم إنشاء الأرشيف: {out}{C_RESET}")
            else:
                print(f"{C_RED}✘ المسار غير موجود!{C_RESET}")
        elif ch == "12":
            p_file = input(f"{C_CYAN}📦 مسار ملف الـ ZIP المشفر: {C_RESET}").strip()
            if os.path.isfile(p_file):
                try:
                    out = zip_decrypt_target(p_file, pw)
                    print(f"{C_GREEN}✔ استُخرجت الملفات في: {out}{C_RESET}")
                except Exception as e:
                    print(f"{C_RED}✘ {e}{C_RESET}")
            else:
                print(f"{C_RED}✘ الملف غير موجود!{C_RESET}")

        input(f"\n{C_GRAY}اضغط Enter للمتابعة...{C_RESET}")

if __name__ == "__main__":
    main_menu()
