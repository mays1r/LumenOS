# CachyOS ships a function that unconditionally runs Fastfetch. Its wide
# layout wraps in Niri columns. Leave personal greeting functions alone.
if test "$(functions --details fish_greeting)" = /usr/share/cachyos-fish-config/cachyos-config.fish
    function fish_greeting
        set_color --bold 9edbff
        printf 'LumenOS'
        set_color 93a9c5
        printf '  /  Niri\n'
        set_color normal
    end
else if not set -q fish_greeting
    set -g fish_greeting
end
set -g fish_color_command 9edbff
set -g fish_color_param e0eaff
set -g fish_color_autosuggestion 77849c
set -g fish_color_error ff95ab
set -g fish_color_quote 93e6ce
if type -q starship
    starship init fish | source
end
