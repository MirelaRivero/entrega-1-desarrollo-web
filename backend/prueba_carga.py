import time
import statistics
import concurrent.futures
import requests

URL = "http://localhost:9000/api/v1/inventory/products"
TOTAL_REQUESTS = 100
CONCURRENCY = 10

def hacer_peticion(_):
    t0 = time.perf_counter()
    r = requests.get(URL, timeout=5)
    ms = (time.perf_counter() - t0) * 1000
    return r.status_code, ms

if __name__ == "__main__":
    inicio = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=CONCURRENCY) as executor:
        resultados = list(executor.map(hacer_peticion, range(TOTAL_REQUESTS)))
    duracion = time.perf_counter() - inicio

    latencias = [ms for _, ms in resultados]
    errores = sum(1 for code, _ in resultados if code != 200)
    latencias.sort()
    p95 = latencias[int(len(latencias) * 0.95) - 1]

    print(f"=== REPORTE DE CARGA MÓDULO 9 (API Gateway + Inventory) ===")
    print(f"Peticiones totales : {TOTAL_REQUESTS} | Concurrencia: {CONCURRENCY} hilos")
    print(f"Duración total     : {duracion:.2f} s | Throughput: {TOTAL_REQUESTS/duracion:.2f} req/s")
    print(f"Latencia promedio  : {statistics.mean(latencias):.2f} ms | p95: {p95:.2f} ms")
    print(f"Tasa de error      : {errores}/{TOTAL_REQUESTS} ({(errores/TOTAL_REQUESTS)*100:.1f}%)")
