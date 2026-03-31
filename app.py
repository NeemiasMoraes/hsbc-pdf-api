from flask import Flask, request, jsonify, send_file
from flask_cors import CORS
import base64, io
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject, NumberObject
from datetime import date, timedelta

app = Flask(__name__)
CORS(app)

# Blanked template (base64) — embedded at deploy time
TEMPLATE_B64 = open('template_b64.txt').read().strip()

MONTHS = ['January','February','March','April','May','June',
          'July','August','September','October','November','December']
M3 = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec']

def make_ops(fields):
    ops = [b'BT\n0 g']
    cf, cs = None, None
    for font, size, x, y, text in fields:
        if font != cf or size != cs:
            ops.append(f'/{font} {size} Tf'.encode())
            cf, cs = font, size
        ops.append(f'1 0 0 1 {x} {y} Tm'.encode())
        esc = text.replace('\\','\\\\').replace('(','\\(').replace(')','\\)')
        ops.append(f'({esc})Tj'.encode())
    ops.append(b'ET')
    return b'\n'.join(ops)

def set_stream(writer, pg, new_raw):
    page = writer.pages[pg]
    co = page['/Contents']
    if hasattr(co,'get_object'): co=co.get_object()
    obj = co[0].get_object() if isinstance(co,list) else co
    obj._data = new_raw
    obj[NameObject('/Length')] = NumberObject(len(new_raw))
    for k in ['/Filter','/DecodeParms']:
        if NameObject(k) in obj: del obj[NameObject(k)]

def fmt_date(d):
    return f"{str(d.day).rjust(2)} {M3[d.month-1]} {str(d.year)[2:]}"

def build_dates(y, m, d):
    start = date(y, m, 1)
    end   = date(y, m, d)
    total = (end - start).days
    dates = []
    for i in range(9):
        dt = start + timedelta(days=round(i * total / 8))
        dates.append(dt)
    dates[8] = end
    return dates

@app.route('/generate', methods=['POST'])
def generate():
    data = request.json
    short_name = data.get('shortName','')
    full_name  = data.get('fullName','')
    addr2      = data.get('addr2','')
    city       = data.get('city','')
    postcode   = data.get('postcode','')
    last5      = data.get('last5','')
    end_day    = int(data.get('endDay', 31))
    month      = int(data.get('month', 1))
    year       = int(data.get('year', 2026))

    acc    = '140' + last5
    iban   = 'GB56HBUK401664' + acc
    period = f'1 {MONTHS[month-1]} {year} to {end_day} {MONTHS[month-1]} {year}'

    bare  = full_name.replace('Mr ','').replace('Mrs ','').replace('Ms ','').replace('Dr ','').strip()
    txN1  = bare[:18]
    txN2  = bare.upper()[:18]
    txN3  = bare[:18]

    dates = build_dates(year, month, end_day)
    dY    = [355.6, 321.4, 298.6, 275.8, 207.4, 139.0, 116.2, 93.4, 69.1]

    # Build field list
    p1f = [
        ('F1', 9,  76.8,  679.3, short_name),
        ('F1', 9,  76.8,  668.5, addr2),
        ('F1', 9,  76.8,  657.7, city),
        ('F1', 9,  76.8,  646.9, postcode),
        ('F1', 9,  371.7, 508.9, iban),
        ('F2', 12, 68.4,  491.5, period),
        ('F1', 9,  68.4,  442.9, full_name),
        ('F1', 9,  430.8, 442.9, acc),
        ('F1', 8,  156.3, 355.6, txN1),
        ('F1', 8,  156.3, 344.2, txN2),
        ('F1', 8,  156.3, 332.8, txN3),
    ]
    for i, y_coord in enumerate(dY):
        p1f.append(('F2' if i == 8 else 'F1', 8, 69.3, y_coord, fmt_date(dates[i])))

    p2f = [
        ('F2', 12, 68.4,  707.8, period),
        ('F1', 9,  68.4,  667.3, full_name),
        ('F1', 9,  430.8, 667.3, acc),
    ]

    # Load template and apply
    raw_pdf  = base64.b64decode(TEMPLATE_B64)
    reader   = PdfReader(io.BytesIO(raw_pdf))

    def get_raw(page):
        co = page['/Contents']
        if hasattr(co,'get_object'): co=co.get_object()
        if isinstance(co,list): return b''.join(c.get_object().get_data() for c in co)
        return co.get_data()

    raw1 = get_raw(reader.pages[0]) + b'\n' + make_ops(p1f)
    raw2 = get_raw(reader.pages[1]) + b'\n' + make_ops(p2f)

    writer = PdfWriter()
    writer.append(reader)
    set_stream(writer, 0, raw1)
    set_stream(writer, 1, raw2)

    buf = io.BytesIO()
    writer.write(buf)
    buf.seek(0)

    filename = f"HSBC_{full_name.replace(' ','_')}.pdf"
    return send_file(buf, mimetype='application/pdf',
                     as_attachment=True, download_name=filename)

@app.route('/health')
def health():
    return jsonify({'status': 'ok'})

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)
