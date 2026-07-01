from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from datetime import datetime
from zoneinfo import ZoneInfo
from datetime import datetime, timezone, timedelta
import psycopg2
import psycopg2.pool

# ================= DATABASE =================
import os
pool = psycopg2.pool.SimpleConnectionPool(
    1,
    10,
    host=os.getenv("DB_HOST"),
    port=int(os.getenv("DB_PORT", "5432")),
    database=os.getenv("DB_NAME"),
    user=os.getenv("DB_USER"),
    password=os.getenv("DB_PASSWORD"),
    sslmode="require"
)

def get_conn():
    return pool.getconn()

def release_conn(conn):
    pool.putconn(conn)

app = FastAPI(title="API Smart Feeder", version="1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ================= MODEL =================

class PakanLog(BaseModel):
    jenis_pakan: str
    target_gram: float
    aktual_gram: float
    out_gram: float
    jarak_ultrasonik: float
    status_pakan: str
    waktu_pakan: str
    status_stok: str

    action: str
    codenumber: int
    mode: str
    status_koneksi: str        
    rssi:int 
    esp_millis: int
    
class SettingPakan(BaseModel):
    jumlah_ayam: int
    pakan_per_ayam: float
    jenis_pakan: str
    jadwal1: str
    jadwal2: str

# ================= ROOT =================

@app.get("/")
def root():
    return {"status": "running", "api": "Smart Feeder"}

# ================= INSERT DATA =================

@app.post("/pakan-log")
def tambah_data(data: PakanLog):
    conn = get_conn()
    cursor = None  # 

    try:
        from datetime import datetime, timezone, timedelta

        try:
            # support +07:00 di semua versi Python
            dt_wib = datetime.strptime(data.waktu_pakan, "%Y-%m-%dT%H:%M:%S+07:00")
            # simpan sebagai UTC ke DB
            wib_offset = timezone(timedelta(hours=7))
            dt_wib = dt_wib.replace(tzinfo=wib_offset)
        except ValueError:
            # fallback kalau format beda
            dt_wib = datetime.fromisoformat(data.waktu_pakan)

        cursor = conn.cursor()

        cursor.execute(
            """
            INSERT INTO pakan_log
            (
                jenis_pakan,
                target_gram,
                aktual_gram,
                out_gram,
                jarak_ultrasonik,
                status_pakan,
                waktu_pakan,
                status_stok,
                action,
                codenumber,
                mode,
                status_koneksi,
                rssi,
                esp_millis
            )
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            (
                data.jenis_pakan,
                data.target_gram,
                data.aktual_gram,
                data.out_gram,
                data.jarak_ultrasonik,
                data.status_pakan,
                dt_wib,
                data.status_stok,
                data.action,
                data.codenumber,
                data.mode,
                data.status_koneksi,
                data.rssi,
                data.esp_millis
            )
        )

        conn.commit()
        return {"success": True, "message": "Data berhasil disimpan"}

    except ValueError as e:
        #tangkap format waktu yang salah secara spesifik
        conn.rollback()
        raise HTTPException(
            status_code=422,
            detail=f"Format waktu_pakan tidak valid (gunakan YYYY-MM-DD HH:MM:SS): {e}"
        )

    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))

    finally:
        if cursor:
            cursor.close()  
        release_conn(conn)

# ================= LIHAT DATA =================
@app.get("/pakan-log")
def lihat_data(limit: int = 100, offset: int = 0):
    conn = get_conn()
    cursor = None

    try:
        cursor = conn.cursor()

        cursor.execute(
                """
                SELECT
                    jenis_pakan,
                    target_gram,
                    aktual_gram,
                    out_gram,
                    jarak_ultrasonik,
                    status_pakan,
                    waktu_pakan,
                    status_stok,
                    codenumber,
                    mode,
                    esp_millis,
                    status_koneksi,
                    rssi,
                    action
                FROM pakan_log
                WHERE waktu_pakan >= NOW() - INTERVAL '24 hours'
                ORDER BY waktu_pakan DESC
                LIMIT %s OFFSET %s
                """,
                (limit, offset)
            )

        rows = cursor.fetchall()
        hasil = []

        for row in rows:
            waktu = row[6]

            if isinstance(waktu, datetime):
                if waktu.tzinfo is None:
                    waktu = waktu.replace(tzinfo=ZoneInfo("UTC"))

                waktu_str = (
                    waktu.astimezone(ZoneInfo("Asia/Jakarta"))
                        .strftime("%d/%m/%Y %H:%M:%S")
                )
            else:
                waktu_str = str(waktu)

            hasil.append({
                "jenis_pakan":      row[0],
                "target_gram":      row[1],
                "aktual_gram":      row[2],
                "out_gram":         row[3],
                "jarak_ultrasonik": row[4],
                "status_pakan":     row[5],
                "waktu_pakan":      waktu_str,
                "status_stok":      row[7],
                "codenumber":       row[8],
                "mode":             row[9],
                "esp_millis":       row[10],
                "status_koneksi":   row[11],
                "rssi":             row[12],
                "action":           row[13],
            })

        return hasil

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    finally:
        if cursor:
            cursor.close()
        release_conn(conn)
        
@app.get("/setting-pakan")
def get_setting():
    conn = get_conn()
    cursor = None

    try:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                jumlah_ayam,
                pakan_per_ayam,
                jenis_pakan,
                jadwal1,
                jadwal2
            FROM setting_pakan
            LIMIT 1
        """)

        row = cursor.fetchone()

        if not row:
            raise HTTPException(
                status_code=404,
                detail="Setting pakan belum tersedia"
            )

        return {
            "jumlah_ayam": row[0],
            "pakan_per_ayam": row[1],
            "jenis_pakan": row[2],
            "jadwal1": str(row[3]),
            "jadwal2": str(row[4])
        }

    finally:
        if cursor:
            cursor.close()
        release_conn(conn)
        
@app.put("/setting-pakan")
@app.post("/setting-pakan")
def update_setting(data: SettingPakan):
    conn = get_conn()
    cursor = None

    try:
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE setting_pakan
            SET
                jumlah_ayam = %s,
                pakan_per_ayam = %s,
                jenis_pakan = %s,
                jadwal1 = %s,
                jadwal2 = %s
            WHERE id = 1
        """,
        (
            data.jumlah_ayam,
            data.pakan_per_ayam,
            data.jenis_pakan,
            data.jadwal1,
            data.jadwal2
        ))

        conn.commit()

        return {
            "success": True,
            "message": "Setting berhasil diperbarui"
        }

    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))

    finally:
        if cursor:
            cursor.close()
        release_conn(conn)