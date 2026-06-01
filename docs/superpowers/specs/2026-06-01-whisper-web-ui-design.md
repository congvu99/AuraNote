# Whisper Web UI Design

## Muc tieu

Tao giao dien web cuc bo cho Whisper tieng Viet, uu tien de dung hon CLI. Nguoi dung co the upload file audio/video, chon cau hinh nhan dien, bat dau chuyen doi, theo doi tien trinh va doc transcript khi ket qua dang duoc sinh ra.

## Huong thiet ke da chon

Chon huong A: workspace tap trung.

Man hinh chinh gom hai vung:

- Cot trai: quan ly thu muc/file, upload file, cau hinh model, ngon ngu, dinh dang xuat va nut bat dau.
- Vung phai: trang thai job hien tai, thanh tien trinh, log ngan gon, transcript realtime va nut tai ket qua.

Phong cach giao dien lay cam hung tu OpenAI: nen sang, nhieu khoang trang, mau trung tinh, nut hanh dong den/xanh, typography gon, khong dung bo cuc marketing.

## Quan ly file va thu muc

UI can co khu vuc quan ly file theo thu muc de nguoi dung de tim lai ket qua da chuyen doi.

- Thu muc goc mac dinh: `outputs/web`.
- Moi lan chuyen doi tao mot thu muc job rieng theo mau `YYYYMMDD-HHMMSS-ten-file`.
- Trong moi thu muc job luu file goc da upload, metadata job va cac file ket qua.
- Cot trai hien danh sach thu muc/job gan day, co trang thai: dang chay, hoan tat, loi.
- Khi chon mot thu muc/job, vung phai hien transcript, log va cac file co the tai ve.
- Cho phep mo lai ket qua cu ma khong can chay lai model.
- Cho phep xoa job da hoan tat/loi sau khi nguoi dung xac nhan trong modal. Khi xoa, backend xoa ca thu muc job trong `outputs/web`.
- Khong cho xoa job dang `queued` hoac `running` de tranh mat file trong luc Whisper dang ghi ket qua.
- Cho phep huy job dang `downloading`, `queued` hoac `running`. Huy job khong xoa thu muc ngay; job doi sang trang thai `cancelled` de nguoi dung co the xem log roi xoa neu muon.

## Luong su dung

1. Nguoi dung mo web app cuc bo.
2. Keo tha/chon file audio/video, dan link Google Drive cong khai, hoac chon lai mot thu muc ket qua cu.
3. Chon model, mac dinh `large-v3` cho chat luong tieng Viet; co tuy chon `medium` neu can nhanh hon.
4. Bam bat dau.
5. UI hien tien trinh theo giai doan: chuan bi file, tai model neu can, nhan dien, ghi ket qua.
6. Transcript hien dan trong khu vuc review realtime.
7. Khi hoan tat, nguoi dung co the tai/copy TXT, SRT, VTT hoac JSON.
8. Nguoi dung co the tai ve tung file ket qua rieng le hoac tai ca thu muc ket qua duoi dang file ZIP.
9. Neu muon xoa ket qua, nguoi dung bam `Xoa`, xem confirm modal, roi bam `Xoa vinh vien`.
10. Neu dang co job chay va muon chay job khac, nguoi dung bam `Huy job`, xac nhan, backend dung tien trinh hien tai roi mo khoa de job moi co the bat dau.

## Google Drive link cong khai

Ban dau chi ho tro cach dan link Google Drive cong khai, khong can dang nhap Google.

- UI co o `Google Drive link` ben canh upload local.
- Backend trich `file_id` tu cac dang link pho bien: `/file/d/<id>/view`, `open?id=<id>`, `uc?id=<id>`.
- Backend tai file tu endpoint public download cua Google Drive vao thu muc upload tam, sau do tao job nhu file upload local.
- Link phai co quyen `Anyone with the link`. Neu link rieng tu hoac Google tra ve trang HTML thay vi file, UI bao loi ro rang.
- Neu Google Drive khong cung cap ten file, dat ten mac dinh `google-drive-file`.
- Khi dang tai file tu Google Drive, UI hien vong tron tien trinh voi phan tram ben trong va ghi ro nguon `Google Drive`.
- Backend tao job ngay voi trang thai `downloading`, stream tien trinh tai qua SSE, sau khi tai xong moi chuyen sang buoc Whisper.
- Neu Google Drive khong tra ve kich thuoc file, UI van hien trang thai dang tai va dung luong da tai; khi co kich thuoc thi hien phan tram chinh xac.

## Kien truc

Dung Python web app nhe trong chinh repo hien tai.

- Backend chay Whisper local trong virtualenv da cai.
- Backend quan ly mot job dang chay tai mot thoi diem cho ban dau.
- Backend tao va doc thu muc job trong `outputs/web`.
- Backend cung cap API de liet ke job, doc metadata/transcript cu va download file ket qua.
- Backend cung cap API xoa job va API tao job tu Google Drive link cong khai.
- Backend cung cap API huy job dang chay/tai. Worker Whisper phai co handle process de terminate khi huy; luong tai Google Drive kiem tra co huy giua cac chunk.
- Frontend la React + shadcn/ui (build static), server Python render static asset va cung cap API.
- Realtime dung Server-Sent Events hoac stream response de day trang thai, log va transcript segments ve trinh duyet.

## Cau hinh mac dinh

- Model mac dinh: `large-v3`.
- Language: `vi`.
- Task: `transcribe`.
- Device: `cpu`.
- fp16: `False`.
- Threads: `6`.
- Output directory: `outputs/web`.
- ffmpeg path lay tu `.tools/ffmpeg-8.1.1-essentials_build/bin`.

## File ket qua

Moi job hoan tat can co cac file sau neu dinh dang tuong ung duoc chon:

- `transcript.txt`: van ban thuan.
- `transcript.srt`: phu de SRT.
- `transcript.vtt`: phu de WebVTT.
- `transcript.json`: du lieu day du gom segments, timestamp va metadata.
- `job.json`: cau hinh chay, ten file goc, thoi gian tao, model, trang thai va loi neu co.
- `source/<ten-file-goc>`: ban sao file goc de nguoi dung doi chieu.

UI can co nut tai ve cho tung file va nut `Tai tat ca` de tao/tai ZIP cua thu muc job.

## Xu ly loi

UI can hien loi ro rang khi:

- Chua chon file.
- File khong ton tai hoac dinh dang khong doc duoc.
- ffmpeg khong tim thay.
- Model download that bai.
- Whisper job bi loi trong luc chay.
- Khong doc/ghi duoc thu muc `outputs/web`.
- File ket qua da bi xoa hoac khong con ton tai khi nguoi dung bam tai ve.
- Nguoi dung xoa job dang chay.
- Huy job khong tim thay, job da hoan tat, hoac job da bi huy truoc do.
- Link Google Drive khong hop le, khong cong khai, hoac file tai ve rong.
- Mat ket noi khi dang tai file tu Google Drive.

Khi loi xay ra, job dung lai, UI giu log de nguoi dung biet can sua gi.

## Kiem thu

Kiem thu toi thieu:

- Import backend app thanh cong.
- API health tra ve thong tin moi truong.
- Web UI load duoc.
- API liet ke duoc cac thu muc job trong `outputs/web`.
- API xoa duoc job da hoan tat/loi va tu choi xoa job dang chay.
- API huy duoc job dang downloading/running va tra loi ro khi job khong the huy.
- API trich duoc file id tu link Google Drive cong khai va tao job tu file tai ve.
- SSE phat duoc tien trinh tai Google Drive de UI hien vong tron phan tram.
- Mot job mau voi file test ngan trong repo co the chay va tao output.
- File TXT/SRT/VTT/JSON co the tai ve sau khi job hoan tat.
- Nut tai ZIP tra ve day du file trong thu muc job.
- Kiem tra thu cong tren trinh duyet: upload, Google Drive link, progress, transcript, mo lai job cu, tai file, confirm xoa, hoan tat.
