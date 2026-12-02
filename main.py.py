import base64
import io
import zipfile
from datetime import date
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from satcfdi.models import Signer
from satcfdi.pacs.sat import SAT, TipoDescargaMasivaTerceros, EstadoSolicitud

app = FastAPI()

class SolicitudReq(BaseModel):
    cer_b64: str
    key_b64: str
    password: str
    tipo: str  # "Emitidos" o "Recibidos"
    fecha_inicio: str  # "YYYY-MM-DD"
    fecha_fin: str     # "YYYY-MM-DD"

class DescargaReq(BaseModel):
    cer_b64: str
    key_b64: str
    password: str
    tipo: str
    id_solicitud: str

def crear_cliente_sat(cer_b64: str, key_b64: str, password: str):
    signer = Signer.load(
        certificate=base64.b64decode(cer_b64),
        key=base64.b64decode(key_b64),
        password=password
    )
    return SAT(signer=signer), signer.rfc

@app.post("/solicitar")
def solicitar(req: SolicitudReq):
    try:
        sat, rfc = crear_cliente_sat(req.cer_b64, req.key_b64, req.password)
        f_ini = date.fromisoformat(req.fecha_inicio)
        f_fin = date.fromisoformat(req.fecha_fin)

        if req.tipo == "Emitidos":
            res = sat.recover_comprobante_emitted_request(
                fecha_inicial=f_ini,
                fecha_final=f_fin,
                rfc_emisor=rfc,
                tipo_solicitud=TipoDescargaMasivaTerceros.CFDI
            )
        else:
            res = sat.recover_comprobante_received_request(
                fecha_inicial=f_ini,
                fecha_final=f_fin,
                rfc_receptor=rfc,
                tipo_solicitud=TipoDescargaMasivaTerceros.CFDI
            )

        if res.get("CodEstatus") != "5000":
            raise HTTPException(status_code=400, detail=res.get("Mensaje", "Rechazado por el SAT"))

        return {"id_solicitud": res["IdSolicitud"]}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/descargar")
def descargar(req: DescargaReq):
    try:
        sat, _ = crear_cliente_sat(req.cer_b64, req.key_b64, req.password)
        verif = sat.recover_comprobante_status(req.id_solicitud)
        estado = verif.get("EstadoSolicitud")

        if estado != EstadoSolicitud.TERMINADA:
            return {"estatus": str(estado), "archivos": []}

        archivos_xml = []
        for id_paquete in verif.get("IdsPaquetes", []):
            _, paquete_b64 = sat.recover_comprobante_download(id_paquete)
            zip_bytes = base64.b64decode(paquete_b64)
            with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
                for nombre in zf.namelist():
                    if nombre.lower().endswith(".xml"):
                        contenido = zf.read(nombre)
                        archivos_xml.append({
                            "nombre": nombre,
                            "contenido_b64": base64.b64encode(contenido).decode("utf-8")
                        })

        return {"estatus": "Terminada", "archivos": archivos_xml}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))