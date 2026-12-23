# PC 接続ガイド・注意点 (`docs/pc-connection-guide.md`)

OpenSUSI TR-1um USB 1.1 Low-Speed 4-out / 4-in GPIO チップ（`tr_1um_usb_gpio` / `v5c_ack`）を実機 PC と接続する際の外付け回路、USB 列挙（Enumeration）時の注意点、ホスト側からの使い方をまとめます。

> **重要**: 本チップは **Vendor-Specific（`bDeviceClass = 0xFF`）** であり、OS 標準ドライバで挿すだけで動作する完全な Plug & Play（HID / CDC 等）ではありません。また、面積制約による仕様簡略化のため、厳格な PC USB ホスト（xHCI 等）では列挙に失敗するリスクがあります（詳細は §3 参照）。

---

## 1. 必要な外付け回路・配線（`OSS_FRAME_GIO`）

| ピン | 信号名 | 方向 | 接続先 / 外付け部品 | 備考 |
| :---: | :--- | :---: | :--- | :--- |
| `P16` | `VDD` | POWER | **3.3 V** 電源 | デカップリングコンデンサ（`0.1 µF` + `10 µF`）をピン近傍に配置 |
| `P8` | `VSS` | POWER | **GND** | PC USB GND と共通接続 |
| `P1` | `clk` | IN | **12.0 MHz** 発振器（3.3 V） | USB LS 規定精度 `±1.5%`（1.5 Mbps の 8× オーバーサンプリング） |
| `P2` | `rst_n` | IN | アクティブ Low リセット回路 | 電源投入時に Low → High へ立ち上げる（例：RC＋シュミットトリガ / 手動タクトスイッチ） |
| `P15` | `usb_pu_en` | OUT | **1.5 kΩ** 抵抗経由で `D-`（`P4`）へ | チップ内部で `rst_n` に直結。リセット解除で High（3.3 V）となり Low-Speed 接続を通知 |
| `P3` | `usb_dp` | INOUT | USB **D+**（直列 **22〜68 Ω** 推奨） | 動的 `HIZ` 制御（3.3 V CMOS 入出力） |
| `P4` | `usb_dm` | INOUT | USB **D-**（直列 **22〜68 Ω** 推奨） | 動的 `HIZ` 制御（3.3 V CMOS 入出力）＋`P15` からの 1.5 kΩ プルアップ |
| `P5` | `led_cfg` | OUT | 任意：電流制限抵抗＋LED | `SET_CONFIGURATION(1)` 受信で High（`0` なら消灯） |
| `P6, P7, P9, P10` | `gpio_out[0:3]` | OUT | 3.3 V 出力負荷 / LED 等 | 固定出力（リセット時 `4'b0000`） |
| `P11..P14` | `gpio_in[0:3]` | IN | 3.3 V 入力（スイッチ等） | 固定 High-Z 入力。**未接続（フローティング）禁止**（プルアップ / プルダウン必須） |

### 電気的な注意点
- **スルーレート調整（推奨）**: `ngspice` 実測（3.3 V, `C_L = 10 pF`）では立上り/立下りが **`約 22.7 ns`** と高速です。USB 1.1 Low-Speed 規格は **`75〜300 ns`** のため、リンギング抑制と規格適合のため `D+`/`D-` に直列抵抗（22〜68 Ω 程度）と微小な対 GND コンデンサ（数十 pF 程度）を入れて波形を実測調整することを推奨します。
- **USB バス 5 V との誤接続注意**: 本チップは **3.3 V 電源動作**で設計しています。USB `VBUS`（5 V）を直接 `VDD`（`P16`）へ繋がず、必ず 3.3 V レギュレータ経由で供給してください。
- **入力ピン固定**: `gpio_in[3:0]` がフローティングになると不定値や貫通電流の原因になります。未使用入力は GND または 3.3 V へプルダウン／プルアップしてください。

---

## 2. ホスト OS ごとの前提

本チップの記述子情報は以下の通りです（`rtl/top.v`）：
- **USB バージョン**: 1.10 (`0x0110`)
- **`idVendor:idProduct`**: **`1209:0001`** *(試作用プレースホルダ)*
- **クラス**: Vendor-Specific (`0xFF / 0x00 / 0x00`), バスパワー 50 mA 申告 (`bMaxPower = 0x19`)
- **エンドポイント**: EP0（Control, `bMaxPacketSize0 = 8`）のみ。String 記述子なし（`iManufacturer = iProduct = iSerialNumber = 0`）

| OS / 環境 | ドライバ・扱い |
| :--- | :--- |
| **Linux** | **`libusb` / `PyUSB`** で直接アクセス可（最も検証しやすい環境） |
| **macOS** | **`libusb` / `PyUSB`** でアクセス可（OS 標準カーネルドライバ不要） |
| **Windows** | 不明なデバイスとして認識されるため、**Zadig** 等で **WinUSB** ドライバを割り当ててから `libusb` / `PyUSB` でアクセス（WCID / MS OS 記述子なし） |
| **マイコン USB ホスト** | RP2040（PIO-USB 等）や STM32 のホスト機能から直接 EP0 制御するのが最も確実にデバッグ可能 |

---

## 3. PC 接続・USB 列挙時の制約と注意点（重要）

面積 `598 stdcells` に収めるための簡略化により、実機 PC の USB ホストでは以下の点に注意が必要です。

1. **`GET_DESCRIPTOR(CONFIG, wLength=9)` での過剰送信（Babble リスク）**
   - `rtl/top.v` では `wlen_big <= (wLengthL > 8)` の 1 ビット判定のみ行っています。
   - OS が最初に送る `GET_DESCRIPTOR(CONFIG, wLength=9)` に対し、2 パケット目を **1 バイトではなく 8 バイト**返します。
   - 厳格なホストコントローラ／OS（特に xHCI / Windows / macOS）では **Babble / `EPROTO` エラー**となり、列挙に失敗する可能性があります。
2. **`wLengthH`（Setup byte 8）未判定**
   - `wLength = 256 (0x0100)` のように下位バイトが `0x00` だと `wlen_big = 0` となり、記述子が先頭 8 バイトで打ち切られます。
3. **一部標準リクエストは `STALL` を返す**
   - `GET_STATUS`, `GET_CONFIGURATION`, `CLEAR_FEATURE`, `SET_FEATURE`, `GET_INTERFACE` 等は未実装で **`STALL`** を返します。
   - ハブや OS によっては警告ログやリトライが発生します。
4. **受信側 CRC-5 / CRC-16 チェックの省略**
   - ノイズの少ない短距離接続（USB ケーブル直結・良質な基板配線）を前提としています。

> **実チップで列挙が通らない場合の切り分け順**:
> 1. 3.3 V 電源・12.0 MHz クロック・`rst_n` 解除後に `P15 (usb_pu_en)` が `3.3 V` になっているか確認
> 2. オシロ／ロジアナで Bus Reset（SE0）→ `GET_DESCRIPTOR(DEVICE)` 応答（`12 01 10 01 ...`）が出ているか確認
> 3. Linux の `dmesg -w` でエラー種別（`EPROTO` / `device descriptor read/64` / `STALL`）を確認
> 4. PC の xHCI が厳しい場合は、USB 2.0 ハブ経由またはマイコン USB ホスト（PIO-USB 等）で切り分け

---

## 4. サポートする EP0 Control リクエスト

| `bmRequestType` | `bRequest` | 操作 | `wValue` | `wLength` | 動作 |
| :---: | :---: | :--- | :--- | :---: | :--- |
| `0x80` | `0x06` | `GET_DESCRIPTOR` | `0x0100` (DEV) / `0x0200` (CFG) | `<= 8` / `> 8` | 記述子 8B または 18B（`8+8+2`）を送信 |
| `0x00` | `0x05` | `SET_ADDRESS` | `addr[6:0]` | `0` | Status IN ACK 後にアドレス反映 |
| `0x00` | `0x09` | `SET_CONFIGURATION` | `cfg[0]` | `0` | `led_cfg` (`P5`) に `wValue[0]` を出力 |
| `0x40` | `0x01` | **`GPIO_WRITE`** | `data[3:0]` | `0` | `gpio_out[3:0]` (`P6,P7,P9,P10`) へ出力 |
| `0xC0` | `0x03` | **`GPIO_READ`** | `0` | `1` | 1 バイト `{4'h0, gpio_in[3:0]}` (`P11..P14`) を返却 |

---

## 5. ホスト側サンプルコード（Python / `PyUSB`）

Linux（必要に応じて `udev` ルール追加または `sudo`）、macOS、または Zadig で WinUSB 適用済みの Windows で実行できます。

```bash
pip install pyusb
```

```python
import time
import usb.core

VID = 0x1209
PID = 0x0001

dev = usb.core.find(idVendor=VID, idProduct=PID)
if dev is None:
    raise RuntimeError(f"USB device {VID:04x}:{PID:04x} not found")

# SET_CONFIGURATION(1) -> led_cfg (P5) = High
dev.set_configuration(1)

# GPIO_WRITE (bmRequestType=0x40, bRequest=0x01, wValue=data[3:0])
def gpio_write(val: int) -> None:
    dev.ctrl_transfer(0x40, 0x01, val & 0x0F, 0, b"")

# GPIO_READ (bmRequestType=0xC0, bRequest=0x03, wLength=1) -> 4-bit int
def gpio_read() -> int:
    data = dev.ctrl_transfer(0xC0, 0x03, 0, 0, 1)
    return data[0] & 0x0F

# 動作テスト例
for pattern in (0xA, 0x5, 0xF, 0x0):
    gpio_write(pattern)
    in_val = gpio_read()
    print(f"OUT=0x{pattern:X}, IN=0x{in_val:X}")
    time.sleep(0.2)
```

---

## 6. 次リビジョン向けの改善ポイント（テープアウト前なら）

PC での Plug & Play / 列挙成功率を上げる場合、以下の最小修正が効果的です。
1. **`wLength == 9` 対応**: `GET_DESCRIPTOR(CONFIG, 9)` に対し 2 パケット目を 1 バイトで打ち切る（Babble 解消）
2. **`wLengthH` 判定追加**: `wLength >= 18`（上位バイト `!= 0` を含む）を正しく扱う
3. **`GET_STATUS` 対応**: `0x00, 0x00`（2 バイト）を返す
4. **受信側 CRC-5 / CRC-16 チェック**および必要に応じて **HID クラス化**（OS 標準ドライバ対応）
