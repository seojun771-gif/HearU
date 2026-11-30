"""AI 없이 장치(ESP32 + OLED)에 결과 패킷을 보내 화면을 시험한다.

장치 OLED에 처음 켤 때 나오는 IP를 --host로 넣는다. 장치는 UDP 5006번에서 결과를 받는다.

실행:  python device_test.py --host 172.30.1.77 FIRE            # 화재 알림 1번
       python device_test.py --host 172.30.1.77 DOORBELL --conf 65   # 약한 알림(65%)
       python device_test.py --host 172.30.1.77 --all           # 모든 소리를 8초 간격으로
       python device_test.py --host 172.30.1.77 --heartbeat     # 'PC 연결됨' 신호만 10초간
       python device_test.py --host 172.30.1.77 --priority      # 초인종 중 화재 -> 화재가 덮는지, 반대는 대기하는지
USB 케이블(시리얼)로 시험할 때는 serial_bridge.py --port COM3 --test 1 을 쓴다.
"""
import argparse
import socket
import time

from common import LABELS, NAME_TO_ID
from serial_bridge import pack, pack_heartbeat


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("label", nargs="?", help="FIRE, BABY_CRY, DOORBELL, KNOCK, CALL")
    ap.add_argument("--host", required=True, help="장치 IP (OLED 첫 화면에 표시)")
    ap.add_argument("--port", type=int, default=5006)
    ap.add_argument("--conf", type=int, default=92, help="신뢰도 0~100 (기본 92)")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--heartbeat", action="store_true")
    ap.add_argument("--priority", action="store_true")
    ap.add_argument("--gap", type=float, default=8.0, help="--all 간격(초)")
    a = ap.parse_args()

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    dst = (a.host, a.port)

    def send(name, conf=a.conf):
        cid = NAME_TO_ID[name]
        pkt = pack(cid, conf, LABELS[cid]["priority"])
        sock.sendto(pkt, dst)
        print(f"-> {name}({LABELS[cid]['ko']}) {conf}%  {pkt.hex(' ').upper()}")

    def heartbeat(seconds):
        end = time.time() + seconds
        while time.time() < end:
            sock.sendto(pack_heartbeat(), dst)
            time.sleep(2)

    if a.heartbeat:
        print("하트비트 10초 (OLED 상단 PC 표시가 켜져야 함)")
        heartbeat(10)
    elif a.all:
        for l in LABELS.values():
            if l["name"] == "UNKNOWN":
                continue
            send(l["name"])
            heartbeat(a.gap)
    elif a.priority:
        print("1) 초인종 -> 2초 뒤 화재: 화재가 바로 덮어야 함")
        send("DOORBELL"); heartbeat(2); send("FIRE")
        heartbeat(4)
        print("2) 화재 표시 중 문 두드림: 화재가 끝날 때까지 기다렸다가 표시돼야 함")
        send("KNOCK")
    elif a.label:
        send(a.label.upper())
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
