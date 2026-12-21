#!/usr/bin/env python
"""Diagnostic de temporisation M-036.
Mesure individuellement chaque opération pour identifier les blocages.
"""

import time
import csv
import json
import subprocess
import os
import urllib.request
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

CSV_PATH = Path(__file__).resolve().parents[1] / "reports" / "campaigns" / "diagnose_timing.csv"
SERVER_URL = 'http://127.0.0.1:8000'
ESP32_HOST = os.getenv("ESP32_HOST", "").strip()
ESP32_URL = f"http://{ESP32_HOST}" if ESP32_HOST else None


def get_api_health():
    """Mesure la durée exacte d'une requête health API."""
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(SERVER_URL + '/api/v1/health', timeout=5) as resp:
            latency = (time.perf_counter() - start) * 1000
            return resp.status, latency, None
    except Exception as e:
        return 0, 0, str(e)


def get_esp32_status():
    """Mesure la durée exacte d'une requête ESP32 status."""
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(ESP32_URL + '/api/status', timeout=5) as resp:
            data = json.loads(resp.read().decode())
            latency = (time.perf_counter() - start) * 1000
            return resp.status, data.get('rssi'), data.get('uptime'), data.get('free_heap'), data.get('wifi_channel'), latency, None
    except Exception as e:
        return 0, 0, 0, 0, 0, 0, str(e)


def main():
    print('DIAGNOSTIC M-036: Mesure de temporisation')
    print('Serveur:', SERVER_URL)
    if not ESP32_URL:
        raise SystemExit("Configurer ESP32_HOST avant le diagnostic physique")
    CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    print()
    
    # Setup CSV
    with open(CSV_PATH, 'w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['iteration', 'opération', 'échéance_théorique_s', 'instant réel_s', 'retard_s', 
                         'durée_traitement_ms', 'statut', 'détails'])
    
    with open(CSV_PATH, 'a', newline='') as f:
        writer = csv.writer(f)
        
        # D01: Temporisation seule - 60s avec intervalle 5s
        print('=== TEST D01: Temporisation seule (60s, intervalle 5s) ===')
        start_time = time.monotonic()
        target_time = start_time
        measurement_n = 0
        
        loop_start = time.perf_counter()
        while time.perf_counter() - loop_start < 60:
            current = time.perf_counter()
            target_time = start_time + measurement_n * 5
            
            if current < target_time:
                time_to_sleep = target_time - current
                time.sleep(min(time_to_sleep, 1))
            
            # Record measurement
            elapsed = time.perf_counter() - start_time
            with open(CSV_PATH, 'a', newline='') as f:
                writer = csv.writer(f)
                writer.writerow([
                    measurement_n, 'd01_timing', round(target_time - start_time, 3),
                    round(current - start_time, 3), round(target_time - current, 3),
                    0, 'OK', ''
                ])
            
            measurement_n += 1
        
        loop_duration = time.perf_counter() - loop_start
        print('D01: %d mesures en %.1fs' % (measurement_n, loop_duration))
        print()
        
        # D02: API locale - 10 requêtes
        print('=== TEST D02: API locale (10 requêtes health) ===')
        for i in range(10):
            status, latency_ms, error = get_api_health()
            instant = time.perf_counter()
            with open(CSV_PATH, 'a', newline='') as f:
                writer = csv.writer(f)
                writer.writerow([
                    i+1, 'd02_api_health', '', round(instant - start_time, 3),
                    '', latency_ms, 'API %d' % status, error or ''
                ])
            print('  Requête %d: %d ms' % (i+1, latency_ms))
        print()
        
        # D03: ESP32 physique direct - 10 requêtes
        print('=== TEST D03: ESP32 physique direct (10 requêtes ping) ===')
        for i in range(10):
            start = time.perf_counter()
            try:
                req = urllib.request.urlopen(ESP32_URL + '/api/ping', timeout=5)
                data = json.loads(req.read().decode())
                latency = (time.perf_counter() - start) * 1000
                rssi = data.get('rssi', 'N/A')
                with open(CSV_PATH, 'a', newline='') as f:
                    writer = csv.writer(f)
                    writer.writerow([
                        i+1, 'd03_esp32_ping', '', round(time.perf_counter() - start_time, 3),
                        '', latency, '200', 'RSSI=%s' % rssi
                    ])
            except Exception as e:
                latency = (time.perf_counter() - start) * 1000
                with open(CSV_PATH, 'a', newline='') as f:
                    writer = csv.writer(f)
                    writer.writerow([
                        i+1, 'd03_esp32_ping', '', round(time.perf_counter() - start_time, 3),
                        '', latency, '0', str(e)
                    ])
            print('  Requête %d: %d ms' % (i+1, latency))
        print()
        
        # D04: Communication complète via Uvicorn
        print('=== TEST D04: Communication complète via Uvicorn (10 requêtes esp32/ping) ===')
        for i in range(10):
            start = time.perf_counter()
            try:
                with urllib.request.urlopen(SERVER_URL + '/api/v1/esp32/ping', timeout=10) as resp:
                    data = resp.read().decode()
                    latency = (time.perf_counter() - start) * 1000
                    with open(CSV_PATH, 'a', newline='') as f:
                        writer = csv.writer(f)
                        writer.writerow([
                            i+1, 'd04_uvicorn_esp32', '', round(time.perf_counter() - start_time, 3),
                            '', latency, '200', data[:50] if data else ''
                        ])
            except Exception as e:
                latency = (time.perf_counter() - start) * 1000
                with open(CSV_PATH, 'a', newline='') as f:
                    writer = csv.writer(f)
                    writer.writerow([
                        i+1, 'd04_uvicorn_esp32', '', round(time.perf_counter() - start_time, 3),
                        '', latency, '0', str(e)[:50]
                    ])
            print('  Requête %d: %d ms' % (i+1, latency))
        print()
        
        # D05: Surveillance des ressources (sans psutil)
        print('=== TEST D05: Surveillance des ressources ===')
        try:
            # Utiliser tasklist Windows pour lister les processus
            for i in range(5):
                # Obtenir les infos processus via wmic ou tasklist
                result = subprocess.run(['tasklist', '/FI', 'PID eq %d' % os.getpid(), '/FO', 'CSV'], 
                                       capture_output=True, text=True, timeout=5)
                cpu_line = '0'
                mem_kb = '0'
                if result.returncode == 0:
                    # Parse CSV output
                    parts = result.stdout.strip().split(',')
                    if len(parts) > 4:
                        mem_kb = parts[-1].strip('"')
                
                # Lecture CPU via clock difference (approximation)
                # On mesure le temps d'attention comme proxy
                time.sleep(0.5)
                cpu_approx = '0.0'
                mem_mb = str(int(float(mem_kb) / 1024)) if mem_kp.isdigit() else '0'
                
                with open(CSV_PATH, 'a', newline='') as f:
                    writer = csv.writer(f)
                    writer.writerow([
                        i+1, 'd05_monitoring', '', round(time.perf_counter() - start_time, 3),
                        '', float(cpu_approx), 'CPU approx %s' % cpu_approx, 'RAM %d MB' % int(float(mem_kb)/1024) if mem_kb.isdigit() else 'RAM 0'
                    ])
                print('  Itération %d: lecture processus Windows' % (i+1))
        except Exception as e:
            print('  Erreur surveillance: %s' % str(e)[:50])
            with open(CSV_PATH, 'a', newline='') as f:
                writer = csv.writer(f)
                writer.writerow(['1', 'd05_error', '', '', '', '0', 'Erreur: %s' % str(e)[:30], ''])
        print()
        
        # D06: Instrumentation complète - boucle courte
        print('=== TEST D06: Instrumentation complète (boucle 60s, intervalle 10s) ===')
        start_time = time.monotonic()
        measurement_n = 0
        iteration_start = time.perf_counter()
        
        while time.perf_counter() - iteration_start < 60:
            iter_start = time.perf_counter()
            target_time = start_time + measurement_n * 10
            
            # Wait until target
            current = time.perf_counter()
            if current < target_time:
                time.sleep(min(target_time - current, 2))
            
            # Measure each operation individually
            api_start = time.perf_counter()
            api_result = get_api_health()
            api_dur = (time.perf_counter() - api_start) * 1000
            api_status = api_result[0]
            api_latency = api_result[1]
            api_error = api_result[2] if len(api_result) > 2 else ''
            
            esp_start = time.perf_counter()
            esp_result = get_esp32_status()
            esp_dur = (time.perf_counter() - esp_start) * 1000
            esp_status = esp_result[0]
            esp_rssi = esp_result[1]
            esp_uptime = esp_result[2]
            esp_free_heap = esp_result[3]
            esp_wifi_channel = esp_result[4]
            esp_latency = esp_result[5]
            esp_error = esp_result[6] if len(esp_result) > 6 else ''
            
            # Write CSV
            file_start = time.perf_counter()
            with open(CSV_PATH, 'a', newline='') as f:
                writer = csv.writer(f)
                writer.writerow([
                    measurement_n, 'd06_full', round(target_time - start_time, 3),
                    round(time.perf_counter() - start_time, 3), round(target_time - time.perf_counter(), 3),
                    api_dur + esp_dur + (time.perf_counter() - file_start) * 1000,
                    'API=%d ESP=%d' % (api_status, esp_status), ''
                ])
            file_dur = (time.perf_counter() - file_start) * 1000
            
            elapsed = time.perf_counter() - start_time
            with open(CSV_PATH, 'a', newline='') as f:
                writer = csv.writer(f)
                writer.writerow([
                    measurement_n, 'd06_stats', '', round(elapsed, 3),
                    '', api_dur + esp_dur + file_dur, '%d/%d' % (api_status, esp_status),
                    'api=%.1f esp=%.1f file=%.1f' % (api_dur, esp_dur, file_dur)
                ])
            
            measurement_n += 1
        
        total_dur = time.perf_counter() - iteration_start
        print('D06: %d mesures en %.1fs' % (measurement_n, total_dur))
    
    print()
    print('=== DIAGNOSTIC TERMINÉ ===')
    print('Résultats enregistrés dans: %s' % CSV_PATH)


if __name__ == '__main__':
    main()