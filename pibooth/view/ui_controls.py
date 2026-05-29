# -*- coding: utf-8 -*-
"""Shared on-screen controls (back button, etc.)."""

import pygame

from pibooth import fonts


def draw_back_button(surface, text_color, label=None):
    if label is None:
        from pibooth.language import get_translated_text
        label = get_translated_text('back') or 'Back'
    """Draw top-left back control; return its clickable rect."""
    rect = surface.get_rect()
    pad = max(10, int(min(rect.width, rect.height) * 0.02))
    btn_h = max(36, int(rect.height * 0.07))
    btn_w = max(88, int(rect.width * 0.14))
    btn = pygame.Rect(pad, pad, btn_w, btn_h)

    overlay = pygame.Surface((btn.width, btn.height), pygame.SRCALPHA)
    overlay.fill((0, 0, 0, 140))
    surface.blit(overlay, btn.topleft)
    pygame.draw.rect(surface, text_color, btn, 2, border_radius=10)

    font = pygame.font.Font(fonts.CURRENT, max(18, int(btn.height * 0.42)))
    text = font.render(label, True, text_color)
    surface.blit(text, text.get_rect(center=btn.center))
    return btn


def clear_between_capture_wait(app, skip_countdown=False):
    """End inter-shot wait (3/4-photo mode) and remove preview countdown overlay."""
    app._await_between_captures = False
    app._between_capture_timer = None
    app._between_capture_overlay_n = None
    if skip_countdown:
        app._skip_countdown_once = True
    cam = getattr(app, 'camera', None)
    if cam is not None and hasattr(cam, '_hide_overlay'):
        cam._hide_overlay()


def find_back_event(display_size, events, back_rect):
    """Return the first event that activates the back button."""
    if back_rect is None:
        return None
    from pibooth.utils import get_event_pos

    for event in events:
        if event.type == pygame.KEYDOWN and event.key in (pygame.K_ESCAPE, pygame.K_b):
            return event
        if (event.type == pygame.MOUSEBUTTONUP and event.button in (1, 2, 3)) \
                or event.type == pygame.FINGERUP:
            pos = get_event_pos(display_size, event)
            if back_rect.collidepoint(pos):
                return event
    return None
