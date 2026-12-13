/* Receive only idle/resumed events. Never read keys or pointer positions. */
#include <string.h>
#include <unistd.h>
#include <wayland-client.h>
#include "idle.h"
static struct wl_seat *seat;
static struct ext_idle_notifier_v1 *idle;
static void add(void *data, struct wl_registry *r, uint32_t name, const char *iface, uint32_t ver) {
    if (!seat && !strcmp(iface, "wl_seat"))
        seat = wl_registry_bind(r, name, &wl_seat_interface, 1);
    if (!strcmp(iface, "ext_idle_notifier_v1"))
        idle = wl_registry_bind(r, name, &ext_idle_notifier_v1_interface, 1);
}
static void remove_global(void *d, struct wl_registry *r, uint32_t n) {}
static void away(void *d, struct ext_idle_notification_v1 *n) { if (write(1, "1", 1)<0) _exit(1); }
static void back(void *d, struct ext_idle_notification_v1 *n) { if (write(1, "0", 1)<0) _exit(1); }
int main(void) {
    struct wl_display *display = wl_display_connect(NULL);
    if (!display) return 1;
    struct wl_registry *registry = wl_display_get_registry(display);
    const struct wl_registry_listener global = {add,remove_global};
    wl_registry_add_listener(registry, &global, NULL);
    wl_display_roundtrip(display);
    if (!seat || !idle) return 2;
    struct ext_idle_notification_v1 *watch = ext_idle_notifier_v1_get_idle_notification(idle, 120000, seat);
    const struct ext_idle_notification_v1_listener listener = {away,back};
    ext_idle_notification_v1_add_listener(watch, &listener, NULL);
    while (wl_display_dispatch(display) >= 0) {}
    return 0;
}
