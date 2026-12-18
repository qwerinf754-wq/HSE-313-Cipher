import os, sys, time, base64, hashlib, hmac, getpass
import numpy as np
from cryptography.hazmat.primitives.ciphers.aead import AESGCM, ChaCha20Poly1305
import pyzipper

PIN_HASH = hashlib.sha256(b"313313").hexdigest()
C_RESET, C_BOLD, C_CYAN, C_GREEN, C_YELLOW, C_RED, C_PURPLE, C_BLUE, C_GRAY = "\033[0m", "\033[1m", "\033[96m", "\033[92m", "\033[93m", "\033[91m", "\033[95m", "\033[94m", "\033[90m"
MOD, CHUNK = 256, 2 * 1024 * 1024

def print_banner():
    os.system('clear')
    print(f"{C_CYAN}{C_BOLD}========================================================")
    print(f"   {C_PURPLE}⚛  نظام التناظر الهولوغرافي الأوميغا (HSE-313)  ⚛{C_CYAN}")
    print(f"   {C_GRAY}Omega-Quantum 16D-Lattice + Avalanche + ChaCha20 v9.0{C_CYAN}")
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
        if 2 - attempt > 0:
            print(f"{C_RED}✘ رمز خاطئ! المحاولات المتبقية: {2 - attempt}{C_RESET}")
    sys.exit(f"{C_RED}⛔ تم إغلاق النظام لتجاوز المحاولات المسموحة.{C_RESET}")

def derive_omega_keys(pw: str, salt: bytes):
    d = hashlib.pbkdf2_hmac('sha512', pw.encode('utf-8'), salt, 250000, dklen=512)
    seed = 0.1 + (int.from_bytes(d[:8], 'big') / (2**64)) * 0.8
    a, b = (int.from_bytes(d[8:12], 'big') % 50) + 1, (int.from_bytes(d[12:16], 'big') % 50) + 1
    c, e = (int.from_bytes(d[16:20], 'big') % 50) + 1, (int.from_bytes(d[20:24], 'big') % 50) + 1
    kA = np.array([[a*b+1, a], [b, 1]], dtype=np.int64)
    iA = np.array([[1, -a], [-b, a*b+1]], dtype=np.int64)
    kB = np.array([[c*e+1, c], [e, 1]], dtype=np.int64)
    iB = np.array([[1, -c], [-e, c*e+1]], dtype=np.int64)
    hmac_key, chacha_key = d[24:56], d[56:88]
    L_sub = np.frombuffer(d[88:344], dtype=np.uint8).astype(np.int64).reshape(16, 16) % MOD
    L_mat = np.triu(L_sub, 1) + np.eye(16, dtype=np.int64)
    L_inv = np.eye(16, dtype=np.int64)
    for i in range(15, -1, -1):
        for j in range(i + 1, 16):
            factor = L_mat[i, j] % MOD
            if factor != 0:
                L_inv[i] = (L_inv[i] - factor * L_inv[j]) % MOD
    return seed, kA, kB, iA, iB, hmac_key, chacha_key, L_mat, L_inv

def init_chaos(seed: float) -> float:
    x = seed
    for _ in range(150):
        x = 3.99999 * x * (1.0 - x)
    return x

def next_chaos(x: float, length: int):
    r, scale = 3.99999, 1_000_000_000.0
    vals = [0] * length
    for i in range(length):
        x = r * x * (1.0 - x)
        vals[i] = int(x * scale) % MOD
    return np.array(vals, dtype=np.int64), x

def omega_forward(raw_bytes: bytes, pw: str, salt: bytes):
    seed, kA, kB, _, _, _, _, L_mat, _ = derive_omega_keys(pw, salt)
    x = init_chaos(seed)
    pad_len = (16 - (len(raw_bytes) % 16)) % 16
    if pad_len == 0: pad_len = 16
    padded = raw_bytes + bytes([pad_len] * pad_len)
    b16 = np.frombuffer(padded, dtype=np.uint8).astype(np.int64).reshape(-1, 16)
    lat = (b16 @ L_mat) % MOD
    mat2 = lat.reshape(-1, 2)
    rows = len(mat2)
    ch, _ = next_chaos(x, rows * 2)
    st = np.arange(1, rows + 1, dtype=np.int64)
    tm = np.column_stack((st % MOD, (st * 19) % MOD))
    return (((mat2 @ kA @ kB) + ch.reshape(-1, 2) + tm) % MOD).astype(np.uint8).tobytes()

def omega_backward(cipher_bytes: bytes, pw: str, salt: bytes):
    seed, _, _, iA, iB, _, _, _, L_inv = derive_omega_keys(pw, salt)
    x = init_chaos(seed)
    mat2 = np.frombuffer(cipher_bytes, dtype=np.uint8).astype(np.int64).reshape(-1, 2)
    rows = len(mat2)
    ch, _ = next_chaos(x, rows * 2)
    st = np.arange(1, rows + 1, dtype=np.int64)
    tm = np.column_stack((st % MOD, (st * 19) % MOD))
    un_core = ((((mat2 - ch.reshape(-1, 2) - tm) % MOD) @ iB @ iA) % MOD)
    un_lat = ((un_core.reshape(-1, 16) @ L_inv) % MOD).astype(np.uint8).tobytes()
    pad_len = un_lat[-1]
    if pad_len < 1 or pad_len > 16:
        raise ValueError("فشل فك الشبكة: كلمة المرور خاطئة أو البيانات تالفة!")
    return un_lat[:-pad_len]

def progress(curr: int, tot: int, title: str):
    if tot <= 0: return
    pct = min(100.0, (curr / tot) * 100)
    fill = int(22 * curr // tot)
    bar = f"{C_GREEN}{'#' * fill}{C_GRAY}{'-' * (22 - fill)}{C_RESET}"
    sys.stdout.write(f"\r{C_CYAN}{title}{C_RESET} [{bar}] {C_YELLOW}{pct:5.1f}%{C_RESET} ({C_PURPLE}{curr/1048576:.1f}/{tot/1048576:.1f} MB{C_RESET})")
    sys.stdout.flush()
    if curr >= tot: print()

def enc_text(data: bytes, pw: str) -> bytes:
    salt, nonce = os.urandom(16), os.urandom(12)
    _, _, _, _, _, hkey, ckey, _, _ = derive_omega_keys(pw, salt)
    omega_ct = omega_forward(data, pw, salt)
    cascade_ct = ChaCha20Poly1305(ckey).encrypt(nonce, omega_ct, salt)
    tag = hmac.new(hkey, salt + nonce + cascade_ct, hashlib.sha256).digest()[:8]
    return salt + nonce + tag + cascade_ct

def dec_text(cdata: bytes, pw: str) -> bytes:
    if len(cdata) < 52: raise ValueError("النص المشفر تالف!")
    salt, nonce, tag, cascade_ct = cdata[:16], cdata[16:28], cdata[28:36], cdata[36:]
    _, _, _, _, _, hkey, ckey, _, _ = derive_omega_keys(pw, salt)
    if not hmac.compare_digest(tag, hmac.new(hkey, salt + nonce + cascade_ct, hashlib.sha256).digest()[:8]):
        raise ValueError("فشل التحقق: كلمة المرور خاطئة أو تم التلاعب بالنص!")
    try: omega_ct = ChaCha20Poly1305(ckey).decrypt(nonce, cascade_ct, salt)
    except Exception: raise ValueError("فشل فك طبقة ChaCha20!")
    return omega_backward(omega_ct, pw, salt)

def to_stealth_numbers(raw: bytes) -> str:
    d = "".join(f"{b:03d}" for b in raw)
    return "-".join(d[i:i+4] for i in range(0, len(d), 4))

def from_stealth_numbers(s: str) -> bytes:
    c = s.replace("-", "").replace(" ", "").strip()
    if len(c) % 3 != 0 or not c.isdigit(): raise ValueError("صيغة الأرقام غير صحيحة!")
    return bytes(int(c[i:i+3]) for i in range(0, len(c), 3))

def shred_file(path: str):
    try:
        sz = os.path.getsize(path)
        with open(path, "ba+", buffering=0) as f:
            for pat in (None, bytes([0]) * CHUNK):
                f.seek(0); rem = sz
                while rem > 0:
                    w = min(CHUNK, rem)
                    f.write(os.urandom(w) if pat is None else pat[:w])
                    rem -= w
                f.flush(); os.fsync(f.fileno())
        os.remove(path)
    except Exception as e:
        print(f"\n{C_RED}[تحذير] فشل الحذف الآمن: {e}{C_RESET}")

def enc_file(path: str, pw: str, shred: bool):
    salt = os.urandom(16)
    seed, kA, kB, _, _, _, _, L_mat, _ = derive_omega_keys(pw, salt)
    x, tot, out, step, proc = init_chaos(seed), os.path.getsize(path), path + ".hse", 1, 0
    name = os.path.basename(path)[:14]
    with open(path, "rb") as fin, open(out, "wb") as fout:
        fout.write(salt)
        hm = np.frombuffer(tot.to_bytes(8, 'big'), dtype=np.uint8).astype(np.int64).reshape(-1, 2)
        hc, x = next_chaos(x, 8)
        hs = np.arange(1, 5, dtype=np.int64)
        fout.write((((hm @ kA @ kB) + hc.reshape(-1,2) + np.column_stack((hs % MOD, (hs * 19) % MOD))) % MOD).astype(np.uint8).tobytes())
        step += 4
        if tot == 0: progress(1, 1, name)
        while True:
            chk = fin.read(CHUNK)
            if not chk: break
            proc += len(chk)
            rem16 = (16 - (len(chk) % 16)) % 16
            if rem16 > 0: chk += bytes([0] * rem16)
            b16 = np.frombuffer(chk, dtype=np.uint8).astype(np.int64).reshape(-1, 16)
            mat = ((b16 @ L_mat) % MOD).reshape(-1, 2)
            rows = len(mat)
            ch, x = next_chaos(x, rows * 2)
            st = np.arange(step, step + rows, dtype=np.int64)
            fout.write((((mat @ kA @ kB) + ch.reshape(-1,2) + np.column_stack((st % MOD, (st * 19) % MOD))) % MOD).astype(np.uint8).tobytes())
            step += rows
            progress(proc, tot, name)
    if shred: shred_file(path)

def dec_file(path: str, pw: str, del_enc: bool):
    tsz = os.path.getsize(path)
    if tsz < 24 or (tsz - 24) % 16 != 0: raise ValueError("ملف تالف!")
    out = path[:-4] if path.endswith(".hse") else path + ".dec"
    step, name = 1, os.path.basename(path)[:14]
    with open(path, "rb") as fin:
        salt = fin.read(16)
        seed, _, _, iA, iB, _, _, _, L_inv = derive_omega_keys(pw, salt)
        x = init_chaos(seed)
        hm = np.frombuffer(fin.read(8), dtype=np.uint8).astype(np.int64).reshape(-1, 2)
        hc, x = next_chaos(x, 8)
        hs = np.arange(1, 5, dtype=np.int64)
        osz = int.from_bytes(((((hm - hc.reshape(-1,2) - np.column_stack((hs % MOD, (hs * 19) % MOD))) % MOD) @ iB @ iA) % MOD).astype(np.uint8).tobytes(), 'big')
        step += 4
        if osz < 0: raise ValueError("كلمة المرور خاطئة أو الملف مُعدّل!")
        wr = 0
        if osz == 0:
            open(out, "wb").close(); progress(1, 1, name)
        else:
            with open(out, "wb") as fout:
                while wr < osz:
                    chk = fin.read(CHUNK)
                    if not chk: break
                    mat = np.frombuffer(chk, dtype=np.uint8).astype(np.int64).reshape(-1, 2)
                    rows = len(mat)
                    ch, x = next_chaos(x, rows * 2)
                    st = np.arange(step, step + rows, dtype=np.int64)
                    un_core = ((((mat - ch.reshape(-1,2) - np.column_stack((st % MOD, (st * 19) % MOD))) % MOD) @ iB @ iA) % MOD)
                    raw = ((un_core.reshape(-1, 16) @ L_inv) % MOD).astype(np.uint8).tobytes()
                    tw = raw[:osz - wr]
                    fout.write(tw); wr += len(tw); step += rows
                    progress(wr, osz, name)
    if del_enc: os.remove(path)

def aes256_encrypt_file(path: str, pw: str, shred: bool):
    salt, nonce = os.urandom(16), os.urandom(12)
    key = hashlib.pbkdf2_hmac('sha256', pw.encode('utf-8'), salt, 200000, dklen=32)
    with open(path, "rb") as f: data = f.read()
    ct = AESGCM(key).encrypt(nonce, data, None)
    out = path + ".aes"
    with open(out, "wb") as f: f.write(b"AES256" + salt + nonce + ct)
    if shred: shred_file(path)
    return out

def aes256_decrypt_file(path: str, pw: str, del_enc: bool):
    with open(path, "rb") as f: raw = f.read()
    if not raw.startswith(b"AES256") or len(raw) < 34: raise ValueError("ترويسة AES-256 غير صالحة!")
    salt, nonce, ct = raw[6:22], raw[22:34], raw[34:]
    key = hashlib.pbkdf2_hmac('sha256', pw.encode('utf-8'), salt, 200000, dklen=32)
    try: pt = AESGCM(key).decrypt(nonce, ct, None)
    except Exception: raise ValueError("كلمة مرور AES خاطئة أو الملف تالف!")
    out = path[:-4] if path.endswith(".aes") else path + ".dec"
    with open(out, "wb") as f: f.write(pt)
    if del_enc: os.remove(path)
    return out

def chacha20_encrypt_file(path: str, pw: str, shred: bool):
    salt, nonce = os.urandom(16), os.urandom(12)
    key = hashlib.pbkdf2_hmac('sha256', pw.encode('utf-8'), salt, 200000, dklen=32)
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
    key = hashlib.pbkdf2_hmac('sha256', pw.encode('utf-8'), salt, 200000, dklen=32)
    try: pt = ChaCha20Poly1305(key).decrypt(nonce, ct, None)
    except Exception: raise ValueError("كلمة مرور ChaCha20 خاطئة أو الملف تالف!")
    out = path[:-7] if path.endswith(".chacha") else path + ".dec"
    with open(out, "wb") as f: f.write(pt)
    if del_enc: os.remove(path)
    return out

def zip_encrypt_target(target_path: str, pw: str):
    out_zip = target_path.rstrip("/\\") + ".zip"
    with pyzipper.AESZipFile(out_zip, 'w', compression=pyzipper.ZIP_LZMA, encryption=pyzipper.WZ_AES) as zf:
        zf.setpassword(pw.encode('utf-8'))
        if os.path.isfile(target_path): zf.write(target_path, os.path.basename(target_path))
        else:
            for root, _, files in os.walk(target_path):
                for file in files:
                    full_p = os.path.join(root, file)
                    zf.write(full_p, os.path.relpath(full_p, os.path.dirname(target_path.rstrip("/\\"))))
    return out_zip

def zip_decrypt_target(zip_path: str, pw: str):
    out_dir = zip_path[:-4] + "_extracted" if zip_path.endswith(".zip") else zip_path + "_extracted"
    os.makedirs(out_dir, exist_ok=True)
    with pyzipper.AESZipFile(zip_path, 'r') as zf:
        zf.setpassword(pw.encode('utf-8'))
        try: zf.extractall(out_dir)
        except Exception: raise ValueError("كلمة مرور ZIP خاطئة أو الأرشيف تالف!")
    return out_dir

def main_menu():
    security_gate()
    while True:
        print_banner()
        print(f"\n{C_PURPLE}{C_BOLD}  --- نواة الأوميغا ما بعد الكمومية (HSE-313 v9.0) ---{C_RESET}")
        print(f"{C_BOLD}{C_BLUE}  [1]{C_RESET} تشفير نص مزدوج (16D-Lattice+ChaCha) {C_BOLD}{C_BLUE}[2]{C_RESET} فك تشفير نص مزدوج")
        print(f"{C_BOLD}{C_PURPLE}  [3]{C_RESET} تشفير بالتمويه الرقمي               {C_BOLD}{C_PURPLE}[4]{C_RESET} فك التشفير بالتمويه الرقمي")
        print(f"{C_BOLD}{C_GREEN}  [5]{C_RESET} تشفير ملف واحد (.hse)               {C_BOLD}{C_GREEN}[6]{C_RESET} فك تشفير ملف واحد (.hse)")
        print(f"{C_BOLD}{C_YELLOW}  [7]{C_RESET} تشفير مجلد كامل (.hse)              {C_BOLD}{C_YELLOW}[8]{C_RESET} فك تشفير مجلد كامل (.hse)")
        print(f"\n{C_CYAN}{C_BOLD}  --- المعايير العالمية السريعة ---{C_RESET}")
        print(f"{C_BOLD}{C_CYAN}  [9]{C_RESET} تشفير ملف AES-256-GCM               {C_BOLD}{C_CYAN}[10]{C_RESET} فك تشفير ملف AES-256")
        print(f"{C_BOLD}{C_PURPLE} [11]{C_RESET} تشفير ChaCha20-Poly1305 (للهواتف)   {C_BOLD}{C_PURPLE}[12]{C_RESET} فك تشفير ChaCha20-Poly1305")
        print(f"{C_BOLD}{C_GREEN} [13]{C_RESET} ضغط وتشفير ZIP محمي               {C_BOLD}{C_GREEN}[14]{C_RESET} فك ضغط أرشيف ZIP مشفر")
        print(f"\n{C_BOLD}{C_RED}  [0]{C_RESET} خروج آمن")
        ch = input(f"\n{C_CYAN}⚡ اختر رقم العملية: {C_RESET}").strip()
        if ch == "0": break
        if ch not in {str(i) for i in range(1, 15)}: continue
        pw = getpass.getpass(f"{C_YELLOW}🔑 كلمة مرور التشفير: {C_RESET}")
        if not pw: continue
        if ch == "1":
            t = input(f"{C_CYAN}✎ النص: {C_RESET}")
            print(f"\n{C_GREEN}--- المشفر الأوميغا ---{C_RESET}\n{C_YELLOW}{base64.b64encode(enc_text(t.encode(), pw)).decode()}{C_RESET}")
        elif ch == "2":
            b = input(f"{C_CYAN}📋 المشفر: {C_RESET}").strip()
            try: print(f"\n{C_GREEN}--- الأصلي ---{C_RESET}\n{dec_text(base64.b64decode(b), pw).decode()}")
            except Exception as e: print(f"\n{C_RED}✘ {e}{C_RESET}")
        elif ch == "3":
            t = input(f"{C_CYAN}✎ النص: {C_RESET}")
            print(f"\n{C_PURPLE}--- المموه ---{C_RESET}\n{C_CYAN}{to_stealth_numbers(enc_text(t.encode(), pw))}{C_RESET}")
        elif ch == "4":
            s = input(f"{C_CYAN}🔢 الأرقام: {C_RESET}").strip()
            try: print(f"\n{C_GREEN}--- الأصلي ---{C_RESET}\n{dec_text(from_stealth_numbers(s), pw).decode()}")
            except Exception as e: print(f"\n{C_RED}✘ {e}{C_RESET}")
        elif ch == "5":
            p = input(f"{C_CYAN}📁 مسار الملف: {C_RESET}").strip()
            if os.path.isfile(p):
                s = input(f"{C_RED}🔥 حذف آمن للأصل؟ (y/n): {C_RESET}").strip().lower() == "y"
                enc_file(p, pw, s); print(f"{C_GREEN}✔ تم التشفير الأوميغا!{C_RESET}")
            else: print(f"{C_RED}✘ الملف غير موجود!{C_RESET}")
        elif ch == "6":
            p = input(f"{C_CYAN}📁 مسار الملف (.hse): {C_RESET}").strip()
            if os.path.isfile(p):
                d = input(f"{C_YELLOW}🗑 حذف المشفر بعد الفك؟ (y/n): {C_RESET}").strip().lower() == "y"
                try: dec_file(p, pw, d); print(f"{C_GREEN}✔ تمت الاستعادة!{C_RESET}")
                except Exception as e: print(f"{C_RED}✘ {e}{C_RESET}")
            else: print(f"{C_RED}✘ الملف غير موجود!{C_RESET}")
        elif ch == "7":
            fp = input(f"{C_CYAN}📂 مسار المجلد: {C_RESET}").strip()
            if os.path.isdir(fp):
                s = input(f"{C_RED}🔥 حذف آمن للأصل؟ (y/n): {C_RESET}").strip().lower() == "y"
                fls = [os.path.join(r, f) for r, _, fs in os.walk(fp) for f in fs if not f.endswith(".hse")]
                for i, f in enumerate(fls, 1):
                    print(f"\n{C_YELLOW}[{i}/{len(fls)}]{C_RESET}"); enc_file(f, pw, s)
                print(f"\n{C_GREEN}✔ اكتمل تشفير {len(fls)} ملف.{C_RESET}")
            else: print(f"{C_RED}✘ المجلد غير موجود!{C_RESET}")
        elif ch == "8":
            fp = input(f"{C_CYAN}📂 مسار المجلد المشفر: {C_RESET}").strip()
            if os.path.isdir(fp):
                d = input(f"{C_YELLOW}🗑 حذف المشفر بعد الفك؟ (y/n): {C_RESET}").strip().lower() == "y"
                fls = [os.path.join(r, f) for r, _, fs in os.walk(fp) for f in fs if f.endswith(".hse")]
                ok = 0
                for i, f in enumerate(fls, 1):
                    print(f"\n{C_YELLOW}[{i}/{len(fls)}]{C_RESET}")
                    try: dec_file(f, pw, d); ok += 1
                    except Exception as e: print(f"{C_RED}[تخطي] {e}{C_RESET}")
                print(f"\n{C_GREEN}✔ استُعيد {ok} من {len(fls)} ملف.{C_RESET}")
            else: print(f"{C_RED}✘ المجلد غير موجود!{C_RESET}")
        elif ch == "9":
            p = input(f"{C_CYAN}📁 مسار الملف (AES-256): {C_RESET}").strip()
            if os.path.isfile(p):
                s = input(f"{C_RED}🔥 حذف آمن للأصل؟ (y/n): {C_RESET}").strip().lower() == "y"
                print(f"{C_GREEN}✔ حُفظ: {aes256_encrypt_file(p, pw, s)}{C_RESET}")
            else: print(f"{C_RED}✘ الملف غير موجود!{C_RESET}")
        elif ch == "10":
            p = input(f"{C_CYAN}📁 مسار الملف (.aes): {C_RESET}").strip()
            if os.path.isfile(p):
                d = input(f"{C_YELLOW}🗑 حذف المشفر بعد الفك؟ (y/n): {C_RESET}").strip().lower() == "y"
                try: print(f"{C_GREEN}✔ استُعيد: {aes256_decrypt_file(p, pw, d)}{C_RESET}")
                except Exception as e: print(f"{C_RED}✘ {e}{C_RESET}")
            else: print(f"{C_RED}✘ الملف غير موجود!{C_RESET}")
        elif ch == "11":
            p = input(f"{C_CYAN}⚡ مسار الملف (ChaCha20): {C_RESET}").strip()
            if os.path.isfile(p):
                s = input(f"{C_RED}🔥 حذف آمن للأصل؟ (y/n): {C_RESET}").strip().lower() == "y"
                print(f"{C_GREEN}✔ حُفظ: {chacha20_encrypt_file(p, pw, s)}{C_RESET}")
            else: print(f"{C_RED}✘ الملف غير موجود!{C_RESET}")
        elif ch == "12":
            p = input(f"{C_CYAN}⚡ مسار الملف (.chacha): {C_RESET}").strip()
            if os.path.isfile(p):
                d = input(f"{C_YELLOW}🗑 حذف المشفر بعد الفك؟ (y/n): {C_RESET}").strip().lower() == "y"
                try: print(f"{C_GREEN}✔ استُعيد: {chacha20_decrypt_file(p, pw, d)}{C_RESET}")
                except Exception as e: print(f"{C_RED}✘ {e}{C_RESET}")
            else: print(f"{C_RED}✘ الملف غير موجود!{C_RESET}")
        elif ch == "13":
            p = input(f"{C_CYAN}📦 مسار الملف أو المجلد (ZIP): {C_RESET}").strip()
            if os.path.exists(p): print(f"{C_GREEN}✔ تم إنشاء الأرشيف: {zip_encrypt_target(p, pw)}{C_RESET}")
            else: print(f"{C_RED}✘ المسار غير موجود!{C_RESET}")
        elif ch == "14":
            p = input(f"{C_CYAN}📦 مسار ملف الـ ZIP المشفر: {C_RESET}").strip()
            if os.path.isfile(p):
                try: print(f"{C_GREEN}✔ استُخرجت الملفات في: {zip_decrypt_target(p, pw)}{C_RESET}")
                except Exception as e: print(f"{C_RED}✘ {e}{C_RESET}")
            else: print(f"{C_RED}✘ الملف غير موجود!{C_RESET}")
        input(f"\n{C_GRAY}اضغط Enter للمتابعة...{C_RESET}")

if __name__ == "__main__":
    main_menu()
