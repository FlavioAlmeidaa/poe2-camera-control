"""Ponto de entrada principal do PoE Control (controle virtual por câmera)."""

from __future__ import annotations

import argparse
import queue
import re
import sys
import time
from pathlib import Path

import cv2
import yaml

from .camera import CameraStream
from .controller import VirtualXboxController, is_vigembus_installed, launch_vigembus_installer
from .gestures import ControlSnapshot, GestureEngine
from .hand_tracker import HandTracker, ensure_hand_landmarker_model
from .overlay import render_center_compass, render_hud, render_transparent_overlay
from .tray import HUD_PHASE_NAMES, TrayController, create_windows_shortcut
from .win_overlay import (
    VK_F5,
    VK_F6,
    VK_F7,
    VK_F8,
    VK_F9,
    VK_F10,
    VK_LBUTTON,
    GlobalHotkeys,
    HighResTimer,
    SingleInstanceLock,
    apply_transparent_overlay_style,
    compute_overlay_rect,
    get_cursor_pos,
    get_screen_size,
    is_key_down,
    keep_window_topmost,
    set_window_visible,
)


def _project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _setup_windowless_logging(root: Path) -> None:
    """Redireciona stdout/stderr para arquivo quando rodando via pythonw.exe (sem terminal)."""
    if sys.stdout is None or sys.stderr is None:
        log_file = (root / "poe_control.log").open("a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = log_file
        if sys.stderr is None:
            sys.stderr = log_file


def load_config(config_path: Path) -> dict:
    with config_path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def save_section_position(config_path: Path, section: str, x: int, y: int) -> None:
    """Salva custom_x e custom_y dentro de uma seção específica do YAML preservando comentários."""
    try:
        lines = config_path.read_text(encoding="utf-8").splitlines(keepends=True)
        in_section = False
        for i, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith(f"{section}:") and not line.startswith(" "):
                in_section = True
                continue
            if in_section and stripped and not line.startswith(" ") and not stripped.startswith("#"):
                in_section = False
            if in_section:
                if re.match(r"^\s*custom_x:", line):
                    lines[i] = re.sub(r"^(\s*custom_x:).*$", rf"\1 {int(x)}", line.rstrip("\r\n")) + "\n"
                elif re.match(r"^\s*custom_y:", line):
                    lines[i] = re.sub(r"^(\s*custom_y:).*$", rf"\1 {int(y)}", line.rstrip("\r\n")) + "\n"
        config_path.write_text("".join(lines), encoding="utf-8")
        print(f"[HUD] Posição de '{section}' salva em {config_path.name}: ({x}, {y})")
    except Exception as exc:
        print(f"[HUD] Não foi possível salvar posição de '{section}' no YAML: {exc}")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    root = _project_root()
    parser = argparse.ArgumentParser(
        prog="poe-control",
        description="Controle virtual Xbox 360 por câmera e gestos para Path of Exile 2.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=root / "config" / "poe2_profile.yaml",
        help="Caminho do arquivo YAML de configuração.",
    )
    parser.add_argument(
        "--camera",
        type=int,
        default=None,
        help="Índice da câmera (sobrescreve o valor do YAML).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Executa sem criar controle virtual (apenas preview e teste de gestos).",
    )
    parser.add_argument(
        "--camera-view",
        action="store_true",
        help="Mostra a janela completa com vídeo da webcam (em vez do overlay transparente).",
    )
    parser.add_argument(
        "--fullscreen",
        action="store_true",
        help="Faz o overlay transparente cobrir toda a tela.",
    )
    parser.add_argument(
        "--position",
        choices=["top-right", "top-left", "bottom-right", "bottom-left", "fullscreen"],
        default=None,
        help="Posição do overlay transparente na tela.",
    )
    parser.add_argument(
        "--start-paused",
        action="store_true",
        help="Inicia silenciosamente pausado na bandeja do sistema (aperte F9 para ativar).",
    )
    parser.add_argument(
        "--no-tray",
        action="store_true",
        help="Desativa o ícone na bandeja do sistema.",
    )
    parser.add_argument(
        "--create-shortcut",
        action="store_true",
        help="Cria o atalho clicável 'PoE Control.lnk' na pasta do projeto e encerra.",
    )
    parser.add_argument(
        "--create-desktop-shortcut",
        action="store_true",
        help="Cria o atalho clicável 'PoE Control.lnk' na Área de Trabalho e encerra.",
    )
    parser.add_argument(
        "--setup-assets",
        action="store_true",
        help="Baixa o modelo MediaPipe se estiver ausente e verifica o driver ViGEmBus.",
    )
    parser.add_argument(
        "--install-driver",
        action="store_true",
        help="Abre o instalador do driver ViGEmBus (necessário uma única vez no Windows).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    root = _project_root()
    _setup_windowless_logging(root)
    args = parse_args(argv)

    if args.install_driver:
        return launch_vigembus_installer()

    if args.setup_assets:
        ensure_hand_landmarker_model(root / "models" / "hand_landmarker.task")
        if is_vigembus_installed():
            print("[DRIVER] ViGEmBus já está instalado!")
            return 0
        print("[DRIVER] ViGEmBus não encontrado. Abrindo instalador oficial...")
        return launch_vigembus_installer()

    if args.create_shortcut:
        lnk = create_windows_shortcut(root / "PoE Control.lnk", start_paused=False)
        print(f"[ATALHO] Criado com sucesso: {lnk}")
        return 0

    if args.create_desktop_shortcut:
        desktop = Path.home() / "Desktop"
        if not desktop.exists():
            desktop = Path.home() / "OneDrive" / "Desktop"
        lnk = create_windows_shortcut(desktop / "PoE Control.lnk", start_paused=False)
        print(f"[ATALHO] Criado na Área de Trabalho: {lnk}")
        return 0

    instance_lock = SingleInstanceLock()
    if not instance_lock.acquire():
        print("[AVISO] PoE Control já está em execução (verifique o ícone na bandeja do Windows).")
        return 0

    config = load_config(args.config)

    cam_cfg = config.get("camera", {})
    cam_index = args.camera if args.camera is not None else int(cam_cfg.get("index", 0))
    flip_h = bool(cam_cfg.get("flip_horizontal", True))

    overlay_cfg = config.get("overlay", {})
    use_transparent_overlay = not args.camera_view
    ov_position = "fullscreen" if args.fullscreen else (args.position or overlay_cfg.get("position", "top-right"))
    ov_x, ov_y, ov_w, ov_h = compute_overlay_rect(
        position=ov_position,
        width=int(overlay_cfg.get("width", 500)),
        height=int(overlay_cfg.get("height", 390)),
        margin=int(overlay_cfg.get("margin", 16)),
    )
    # Usa posição personalizada salva anteriormente (garantindo que fique dentro do monitor atual)
    sw, sh = get_screen_size()
    if not args.fullscreen and args.position is None:
        if overlay_cfg.get("custom_x") is not None and overlay_cfg.get("custom_y") is not None:
            ov_x = max(0, min(int(overlay_cfg["custom_x"]), max(0, sw - ov_w)))
            ov_y = max(0, min(int(overlay_cfg["custom_y"]), max(0, sh - ov_h)))
    ov_alpha = int(overlay_cfg.get("alpha", 155))
    click_through = bool(overlay_cfg.get("click_through", True))

    compass_cfg = config.get("center_compass", {})
    use_compass = use_transparent_overlay and bool(compass_cfg.get("enabled", True))
    compass_radius = int(compass_cfg.get("radius", 95))
    compass_offset_y = int(compass_cfg.get("offset_y", 0))
    compass_show_ring = bool(compass_cfg.get("show_ring", True))
    compass_alpha = int(compass_cfg.get("alpha", 155))
    compass_show_aim = bool(compass_cfg.get("show_aim_arrow", True))
    compass_size = (compass_radius + 64) * 2
    compass_x = (sw - compass_size) // 2
    compass_y = (sh - compass_size) // 2 + compass_offset_y
    if compass_cfg.get("custom_x") is not None and compass_cfg.get("custom_y") is not None:
        compass_x = max(0, min(int(compass_cfg["custom_x"]), max(0, sw - compass_size)))
        compass_y = max(0, min(int(compass_cfg["custom_y"]), max(0, sh - compass_size)))

    tracker_cfg = config.get("tracker", {})
    model_path = Path(tracker_cfg.get("model_path", "models/hand_landmarker.task"))
    if not model_path.is_absolute():
        model_path = root / model_path

    engine = GestureEngine(config)
    controller = VirtualXboxController(dry_run=args.dry_run)
    hotkeys = GlobalHotkeys()

    print("=== PoE 2 Camera Control ===")
    print(f"Status do controle: {controller.status_message}")
    if use_transparent_overlay:
        print(f"Modo: OVERLAY TRANSPARENTE ({ov_w}x{ov_h}, alpha={ov_alpha}, always-on-top)")
        print("Atalhos globais (funcionam mesmo dentro do jogo):")
        print("  [F5]  Mover / Travar posição da HUD livremente")
        print("  [F6]  Fases da HUD: 1=Tudo | 2=Só Bússola | 3=Só Mãos+FPS | 4=Nada")
        print("  [F7]  Alternar modo Combate/Inventário (ressincronizar)")
        print("  [F8]  Calibrar centro neutro das mãos")
        print("  [F9]  Pausar / Retomar envio ao jogo")
        print("  [F10] Sair\n")
    else:
        print("Modo: JANELA DE CAMERA (debug)")
        print("Atalhos:")
        print("  [C / F8]  Calibrar centro neutro das mãos")
        print("  [P / F9]  Pausar / Retomar envio ao jogo")
        print("  [Q / F10] Sair\n")

    paused = bool(args.start_paused)
    hud_phase = 1  # 1=Tudo, 2=Só Bússola, 3=Só Mãos+FPS, 4=Nada
    drag_mode = False
    drag_target: str | None = None  # "hud" ou "compass"
    drag_mouse_start = (0, 0)
    drag_win_start = (ov_x, ov_y)

    last_frame_ts = 0.0
    fps_smooth = 0.0
    prev_loop_time = time.perf_counter()
    overlay_styled = False
    compass_styled = False
    last_hud_visible: bool | None = None
    last_compass_visible: bool | None = None
    last_topmost_refresh = 0.0

    tray: TrayController | None = None
    if not args.no_tray:
        tray = TrayController(
            config_path=args.config,
            get_state=lambda: (paused, engine.mode, hud_phase, drag_mode),
        )
        tray.start()
        tray.sync_visual(paused, engine.mode)

    try:
        with (
            HighResTimer(),
            CameraStream(
                camera_index=cam_index,
                width=int(cam_cfg.get("width", 640)),
                height=int(cam_cfg.get("height", 480)),
                fps=int(cam_cfg.get("fps", 60)),
                flip_horizontal=flip_h,
            ) as cam,
            HandTracker(
                model_path=model_path,
                min_detection_confidence=float(tracker_cfg.get("min_detection_confidence", 0.6)),
                min_presence_confidence=float(tracker_cfg.get("min_presence_confidence", 0.6)),
                min_tracking_confidence=float(tracker_cfg.get("min_tracking_confidence", 0.5)),
                mirrored=flip_h,
                infer_width=int(tracker_cfg.get("infer_width", 320)),
                infer_height=int(tracker_cfg.get("infer_height", 240)),
            ) as tracker,
        ):
            window_name = "PoE 2 Camera Overlay" if use_transparent_overlay else "PoE 2 Camera Control"
            compass_window_name = "PoE 2 Center Compass"
            cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
            if use_transparent_overlay:
                cv2.resizeWindow(window_name, ov_w, ov_h)
                cv2.moveWindow(window_name, ov_x, ov_y)
            if use_compass:
                cv2.namedWindow(compass_window_name, cv2.WINDOW_NORMAL)
                cv2.resizeWindow(compass_window_name, compass_size, compass_size)
                cv2.moveWindow(compass_window_name, compass_x, compass_y)

            idle_pump_ts = 0.0
            while True:
                # Hotkeys globais funcionam mesmo com o jogo em foco ou câmera sem frame
                if hotkeys.is_just_pressed(VK_F10):
                    break

                frame, ts = cam.read()
                if frame is None or ts == last_frame_ts:
                    # Mantém bandeja e janela responsivas mesmo se a câmera pausar
                    if tray is not None:
                        try:
                            act = tray.actions.get_nowait()
                            if act == "quit":
                                break
                            tray.actions.put(act)
                        except queue.Empty:
                            pass
                    now_idle = time.perf_counter()
                    if now_idle - idle_pump_ts > 0.02:
                        cv2.waitKey(1)
                        idle_pump_ts = now_idle
                    time.sleep(0.002)
                    continue

                last_frame_ts = ts
                now = time.perf_counter()
                dt = max(now - prev_loop_time, 1e-6)
                prev_loop_time = now
                inst_fps = 1.0 / dt
                fps_smooth = inst_fps if fps_smooth == 0.0 else (0.85 * fps_smooth + 0.15 * inst_fps)

                hands = {} if paused else tracker.detect(frame, ts)

                # Processa ações vindas do menu da bandeja do sistema (System Tray)
                should_quit = False
                toggle_drag_requested = False
                cycle_hud_requested = False
                if tray is not None:
                    while True:
                        try:
                            act = tray.actions.get_nowait()
                        except queue.Empty:
                            break
                        if act == "quit":
                            should_quit = True
                        elif act == "cycle_hud":
                            cycle_hud_requested = True
                        elif act == "toggle_drag":
                            toggle_drag_requested = True
                        elif act == "toggle_pause":
                            paused = not paused
                            if paused:
                                engine.reset()
                                controller.reset_neutral()
                                print("[STATUS] Controle PAUSADO (bandeja).")
                            else:
                                print("[STATUS] Controle RETOMADO (bandeja).")
                        elif act == "toggle_mode":
                            new_mode = engine.toggle_mode_silent()
                            controller.reset_neutral()
                            print(f"[MODO] Ressincronizado via bandeja: {new_mode}")
                        elif act == "calibrate":
                            if engine.calibrate_from_hands(hands):
                                print("[CALIBRACAO] Centro neutro atualizado (bandeja)!")
                            else:
                                print("[CALIBRACAO] Nenhuma mão visível para calibrar.")
                    tray.sync_visual(paused, engine.mode)

                if should_quit:
                    break

                # F6 -> Alterna as 4 fases de visibilidade da HUD
                if cycle_hud_requested or hotkeys.is_just_pressed(VK_F6):
                    hud_phase = (hud_phase % 4) + 1
                    print(f"[HUD] Fase alterada para: {HUD_PHASE_NAMES[hud_phase]}")

                # F5 -> Ativa/desativa modo mover HUD + Bússola livremente e salva posições ao travar
                if use_transparent_overlay and (toggle_drag_requested or hotkeys.is_just_pressed(VK_F5)):
                    drag_mode = not drag_mode
                    drag_target = None
                    if drag_mode:
                        apply_transparent_overlay_style(
                            window_name=window_name,
                            x=ov_x,
                            y=ov_y,
                            width=ov_w,
                            height=ov_h,
                            click_through=False,
                            alpha=225,
                        )
                        if use_compass:
                            apply_transparent_overlay_style(
                                window_name=compass_window_name,
                                x=compass_x,
                                y=compass_y,
                                width=compass_size,
                                height=compass_size,
                                click_through=False,
                                alpha=225,
                            )
                        print("[HUD] MODO MOVER ATIVO: arraste a HUD ou a Bússola. Aperte F5 para travar.")
                    else:
                        apply_transparent_overlay_style(
                            window_name=window_name,
                            x=ov_x,
                            y=ov_y,
                            width=ov_w,
                            height=ov_h,
                            click_through=click_through,
                            alpha=ov_alpha,
                        )
                        save_section_position(args.config, "overlay", ov_x, ov_y)
                        if use_compass:
                            apply_transparent_overlay_style(
                                window_name=compass_window_name,
                                x=compass_x,
                                y=compass_y,
                                width=compass_size,
                                height=compass_size,
                                click_through=True,
                                alpha=compass_alpha,
                            )
                            save_section_position(args.config, "center_compass", compass_x, compass_y)

                # Arraste livre com botão esquerdo do mouse (HUD ou Bússola) enquanto drag_mode estiver ativo
                if drag_mode and use_transparent_overlay:
                    lbtn = is_key_down(VK_LBUTTON)
                    mx, my = get_cursor_pos()
                    if lbtn and drag_target is None:
                        if (
                            use_compass
                            and compass_x <= mx <= compass_x + compass_size
                            and compass_y <= my <= compass_y + compass_size
                        ):
                            drag_target = "compass"
                            drag_mouse_start = (mx, my)
                            drag_win_start = (compass_x, compass_y)
                        elif ov_x <= mx <= ov_x + ov_w and ov_y <= my <= ov_y + ov_h:
                            drag_target = "hud"
                            drag_mouse_start = (mx, my)
                            drag_win_start = (ov_x, ov_y)
                    elif lbtn and drag_target == "compass":
                        compass_x = drag_win_start[0] + (mx - drag_mouse_start[0])
                        compass_y = drag_win_start[1] + (my - drag_mouse_start[1])
                        keep_window_topmost(compass_window_name, compass_x, compass_y, compass_size, compass_size)
                    elif lbtn and drag_target == "hud":
                        ov_x = drag_win_start[0] + (mx - drag_mouse_start[0])
                        ov_y = drag_win_start[1] + (my - drag_mouse_start[1])
                        keep_window_topmost(window_name, ov_x, ov_y, ov_w, ov_h)
                    elif not lbtn and drag_target is not None:
                        drag_target = None

                if hotkeys.is_just_pressed(VK_F7):
                    new_mode = engine.toggle_mode_silent()
                    controller.reset_neutral()
                    print(f"[MODO] Ressincronizado manualmente para: {new_mode}")

                if hotkeys.is_just_pressed(VK_F8):
                    if engine.calibrate_from_hands(hands):
                        print("[CALIBRACAO] Centro neutro atualizado com sucesso!")
                    else:
                        print("[CALIBRACAO] Nenhuma mão visível para calibrar.")

                if hotkeys.is_just_pressed(VK_F9):
                    paused = not paused
                    if paused:
                        engine.reset()
                        controller.reset_neutral()
                        print("[STATUS] Controle PAUSADO.")
                    else:
                        print("[STATUS] Controle RETOMADO.")

                if paused:
                    snap = ControlSnapshot()
                    controller.reset_neutral()
                else:
                    snap = engine.process(hands, ts)
                    controller.apply(snap)

                show_hud = (hud_phase in (1, 3) and not paused) or drag_mode
                show_compass = (hud_phase in (1, 2) and not paused and snap.mode == "COMBAT") or drag_mode

                if use_transparent_overlay:
                    if not overlay_styled or show_hud:
                        hud = render_transparent_overlay(
                            width=ov_w,
                            height=ov_h,
                            hands=hands,
                            snap=snap,
                            fps=fps_smooth,
                            paused=paused,
                            engine=engine,
                            visible=True,
                            drag_mode=drag_mode,
                        )
                        cv2.imshow(window_name, hud)
                else:
                    hud = render_hud(
                        frame=frame,
                        hands=hands,
                        engine=engine,
                        snap=snap,
                        fps=fps_smooth,
                        paused=paused,
                        controller_status=controller.status_message,
                    )
                    cv2.imshow(window_name, hud)

                if use_compass and (not compass_styled or show_compass):
                    compass_img = render_center_compass(
                        size=compass_size,
                        radius=compass_radius,
                        snap=snap,
                        paused=paused,
                        show_ring=compass_show_ring,
                        show_aim_arrow=compass_show_aim,
                        visible=True,
                        drag_mode=drag_mode,
                    )
                    cv2.imshow(compass_window_name, compass_img)

                # Aplica estilo Win32 após o primeiro imshow (quando o HWND já existe)
                if use_transparent_overlay:
                    if not overlay_styled:
                        overlay_styled = apply_transparent_overlay_style(
                            window_name=window_name,
                            x=ov_x,
                            y=ov_y,
                            width=ov_w,
                            height=ov_h,
                            click_through=click_through,
                            alpha=ov_alpha,
                        )
                        last_topmost_refresh = now
                    if use_compass and not compass_styled:
                        compass_styled = apply_transparent_overlay_style(
                            window_name=compass_window_name,
                            x=compass_x,
                            y=compass_y,
                            width=compass_size,
                            height=compass_size,
                            click_through=True,
                            alpha=compass_alpha,
                        )

                    # Controla visibilidade nativa Win32 (SW_HIDE / SW_SHOWNOACTIVATE)
                    if overlay_styled and show_hud != last_hud_visible:
                        set_window_visible(window_name, show_hud, ov_x, ov_y, ov_w, ov_h)
                        last_hud_visible = show_hud
                    if use_compass and compass_styled and show_compass != last_compass_visible:
                        set_window_visible(
                            compass_window_name, show_compass, compass_x, compass_y, compass_size, compass_size
                        )
                        last_compass_visible = show_compass

                    if now - last_topmost_refresh > 2.0:
                        if show_hud:
                            keep_window_topmost(window_name, ov_x, ov_y, ov_w, ov_h)
                        if use_compass and show_compass:
                            keep_window_topmost(
                                compass_window_name, compass_x, compass_y, compass_size, compass_size
                            )
                        last_topmost_refresh = now

                key = cv2.waitKey(1) & 0xFF
                if key in (ord("q"), ord("Q"), 27):
                    break
                elif key in (ord("c"), ord("C")):
                    if engine.calibrate_from_hands(hands):
                        print("[CALIBRACAO] Centro neutro atualizado com sucesso!")
                    else:
                        print("[CALIBRACAO] Nenhuma mão visível para calibrar.")
                elif key in (ord("p"), ord("P")):
                    paused = not paused
                    if paused:
                        engine.reset()
                        controller.reset_neutral()
                        print("[STATUS] Controle PAUSADO.")
                    else:
                        print("[STATUS] Controle RETOMADO.")
    finally:
        if tray is not None:
            tray.stop()
        controller.close()
        cv2.destroyAllWindows()
        instance_lock.release()

    return 0


if __name__ == "__main__":
    sys.exit(main())
