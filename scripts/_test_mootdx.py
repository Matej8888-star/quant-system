"""Quick mootdx connectivity test."""
import socket
from mootdx.quotes import Quotes

servers = [
    ('119.97.185.59', 7709), ('124.70.133.119', 7709),
    ('116.205.183.150', 7709), ('123.60.73.44', 7709),
]

def probe(ip, port, timeout=2.0):
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return True
    except Exception:
        return False

for ip, port in servers:
    ok = probe(ip, port)
    status = "OK" if ok else "TIMEOUT"
    print(f"{ip}:{port} -> {status}")

for ip, port in servers:
    if probe(ip, port):
        try:
            client = Quotes.factory(market='std', server=(ip, port))
            klines = client.bars(symbol='000001', category=4, offset=5)
            print(f"\nSUCCESS {ip}:{port} - {len(klines)} bars for 000001")
            print(klines.tail(3))
            break
        except Exception as e:
            print(f"  {ip}:{port} error: {e}")
