# คู่มือการติดตั้งและ Deploy ขึ้นระบบจริง (Supabase + GitHub + Cloudflare + SlipOK)

## ขั้นตอนที่ 1: ตั้งค่าฐานข้อมูลบน Supabase
1. เข้า [Supabase Dashboard](https://supabase.com/dashboard) → สร้างโปรเจกต์ใหม่
2. ไปที่เมนู **SQL Editor** → เปิดไฟล์ `supabase/schema.sql` → คัดลอกทั้งหมดวางแล้วกด **Run**
3. ไปที่ **Authentication → Providers → Email**:
   - เปิด **Email** (หากต้องการให้ลูกค้าสมัครแล้วเข้าใช้งานได้ทันทีโดยไม่ต้องรอยืนยันอีเมล ให้ปิด **Confirm email**)
4. ไปที่ **Project Settings → API** แล้วจดค่า 3 ตัวไว้:
   - `Project URL` (`SUPABASE_URL`)
   - `anon public` key (`VITE_SUPABASE_ANON_KEY`)
   - `service_role` key (`SUPABASE_SERVICE_ROLE_KEY` — ห้ามเปิดเผยต่อสาธารณะ!)

---

## ขั้นตอนที่ 2: เตรียมค่า SlipOK (ตรวจสลิป PromptPay อัตโนมัติ)
1. เข้าบัญชี **SlipOK** → สร้างสาขา/เชื่อมต่อ Line หรือ API
2. จดค่า 2 ตัวไว้:
   - `SLIPOK_BRANCH_ID`
   - `SLIPOK_API_KEY`
3. เตรียมเบอร์ PromptPay / เลขบัตรประจำตัวผู้รับเงิน (`PROMPTPAY_ID`) และเลขท้าย 4 หลักของบัญชีผู้รับ (`PROMPTPAY_MATCH_DIGITS`)

---

## ขั้นตอนที่ 3: อัปโหลดโปรเจกต์ขึ้น GitHub
1. สร้าง Repository ใหม่บน GitHub (แนะนำตั้งเป็น **Private** สำหรับโค้ด หรือ Public หากต้องการแจกไฟล์ Release ฟรีโดยไม่ต้องใช้ Token)
2. ในโฟลเดอร์ `D:\RobloxAutoRejoiner` รันคำสั่ง:
   ```powershell
   git init
   git add .
   git commit -m "Initial release: Roblox Auto Rejoiner SaaS"
   git branch -M main
   git remote add origin https://github.com/YOUR_USER/YOUR_REPO.git
   git push -u origin main
   ```

---

## ขั้นตอนที่ 4: Deploy เว็บและ API ขึ้น Subdomain บน Cloudflare Pages
1. เข้า **Cloudflare Dashboard → Workers & Pages → Create → Pages → Connect to Git**
2. เลือก Repository ที่เพิ่ง Push ขึ้น GitHub แล้วตั้งค่า Build ดังนี้:
   - **Root directory**: `web`
   - **Build command**: `npm run build`
   - **Build output directory**: `dist`
3. ไปที่ **Settings → Environment variables (Production)** แล้วใส่ค่าทั้งหมดนี้:
   - `VITE_SUPABASE_URL` = Project URL จาก Supabase
   - `VITE_SUPABASE_ANON_KEY` = anon key จาก Supabase
   - `SUPABASE_URL` = Project URL จาก Supabase
   - `SUPABASE_SERVICE_ROLE_KEY` = service_role key จาก Supabase
   - `SLIPOK_BRANCH_ID` = Branch ID จาก SlipOK
   - `SLIPOK_API_KEY` = API Key จาก SlipOK
   - `PROMPTPAY_ID` = เบอร์พร้อมเพย์ผู้รับ (เช่น `0812345678`)
   - `PROMPTPAY_RECEIVER_NAME` = ชื่อบัญชีที่จะโชว์ใต้ QR
   - `PROMPTPAY_MATCH_DIGITS` = เลขท้าย 4 ตัวของบัญชีผู้รับ (เช่น `5678`)
   - `LICENSE_HMAC_SECRET` = สตริงสุ่มยาวๆ 32+ ตัวอักษร (ไว้เซ็นรับรอง License)
   - `HWID_RESET_COOLDOWN_DAYS` = `7`
4. กด **Save and Deploy**
5. ผูก Subdomain: ไปที่ **Custom domains → Set up a custom domain** → พิมพ์ Subdomain ที่ต้องการ เช่น `rejoin.yourdomain.com` → Cloudflare จะตั้งค่า DNS & SSL ให้อัตโนมัติ

---

## ขั้นตอนที่ 5: ตั้งตัวเองเป็น Admin
1. เปิด `https://rejoin.yourdomain.com/register` แล้วสมัครสมาชิกด้วยอีเมลของคุณ
2. กลับไปที่ **Supabase → SQL Editor** แล้วรันคำสั่ง:
   ```sql
   update public.profiles set role = 'admin' where email = 'อีเมลของคุณ@example.com';
   ```
3. รีเฟรชหน้าเว็บ คุณจะเห็นเมนู **หลังบ้าน Admin** ขึ้นมาด้านบนทันที!

---

## ขั้นตอนที่ 6: อัปเดตไฟล์ `.exe` อัตโนมัติผ่าน GitHub Releases
1. บน GitHub Repo ไปที่ **Settings → Secrets and variables → Actions** แล้วเพิ่ม Secrets 2 ตัว:
   - `LICENSE_API_URL` = `https://rejoin.yourdomain.com`
   - `LICENSE_HMAC_SECRET` = ค่าเดียวกับที่ตั้งใน Cloudflare
2. ทุกครั้งที่แก้โปรแกรม Desktop เสร็จ ให้เปลี่ยน `APP_VERSION` ใน `src/config.py` และ `installer/setup.iss` แล้ว Push Tag:
   ```powershell
   git tag v1.0.1
   git push origin v1.0.1
   ```
3. **GitHub Actions** จะ Build `RobloxAutoRejoiner_Setup_v1.0.1.exe` + `SHA256SUMS.txt` ขึ้นหน้า **GitHub Releases** ให้อัตโนมัติ
4. นำลิงก์ดาวน์โหลดจาก GitHub Releases ไปกรอกในหน้า **หลังบ้าน Admin → อัปเดตเวอร์ชัน (GitHub)** เพื่อแจ้งเตือนอัปเดตไปยังเครื่องลูกค้าทุกคน!
