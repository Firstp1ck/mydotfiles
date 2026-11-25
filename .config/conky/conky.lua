-- Conky, a system monitor https://github.com/brndnmtthws/conky
--
-- This configuration file is Lua code. You can write code in here, and it will
-- execute when Conky loads. You can use it to generate your own advanced
-- configurations.
--
-- Try this (remove the `--`):
--
--   print("Loading Conky config")
--
-- For more on Lua, see:
-- https://www.lua.org/pil/contents.html
--
-- Conky Lua API: https://conky.cc/lua

-- Configuration settings: https://conky.cc/config_settings
conky.config = {
  out_to_x = false, -- disable X11
  out_to_wayland = true, -- enable Wayland output
  own_window = true,
  own_window_type = 'override', -- or 'desktop'
  own_window_argb_visual = true, -- transparency
  -- alignment = 'top_left',
  background = true,
  border_width = 5,
  cpu_avg_samples = 2,
  default_color = '#585858',
  default_outline_color = '#96d8ff',
  default_shade_color = '#585858',
  double_buffer = true,
  draw_borders = true,
  draw_graph_borders = true,
  draw_outline = true,
  draw_shades = false,
  extra_newline = false,
  font = 'NotoSansM Nerd Font Mono:bold:size=12',
  gap_x = 60,
  gap_y = 870,
  minimum_height = 5,
  minimum_width = 5,
  net_avg_samples = 2,
  no_buffers = true,
  out_to_console = false,
  out_to_ncurses = false,
  out_to_stderr = false,
  own_window_class = 'Conky',
  own_window_hints = 'undecorated,sticky,below,skip_taskbar,skip_pager',
  show_graph_range = false,
  show_graph_scale = false,
  stippled_borders = 0,
  update_interval = 1.0,
  uppercase = false,
  use_spacer = 'none',
  use_xft = true,
}

-- Variables: https://conky.cc/variables
conky.text = [[
${color #585858}Info:$color ${scroll 32 Conky $conky_version - $sysname $nodename $kernel $machine}
$hr
${color #585858}Uptime:$color $uptime
${color #585858}Frequency (in MHz):$color $freq
${color #585858}Frequency (in GHz):$color $freq_g
${color #585858}RAM Usage:$color $mem/$memmax - $memperc% ${membar 4}
${color #585858}Swap Usage:$color $swap/$swapmax - $swapperc% ${swapbar 4}
${color #585858}CPU Usage:$color $cpu% ${cpubar 4}
${color #585858}Processes:$color $processes  ${color #585858}Running:$color $running_processes
$hr
${color #585858}File systems:
/ $color${fs_used /}/${fs_size /} ${fs_bar 6 /}
${color #585858}Networking:
Up:$color ${upspeed} ${color #585858} - Down:$color ${downspeed}
$hr
${color #585858}Name              PID     CPU%   MEM%
${color #585858} ${top name 1} ${top pid 1} ${top cpu 1} ${top mem 1}
${color #585858} ${top name 2} ${top pid 2} ${top cpu 2} ${top mem 2}
${color #585858} ${top name 3} ${top pid 3} ${top cpu 3} ${top mem 3}
${color #585858} ${top name 4} ${top pid 4} ${top cpu 4} ${top mem 4}
]]