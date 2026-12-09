"""Front and rear bumper mmWave radars (Husky test rig, 2026-12).

Front: on the front bumper, 5 cm up, USB port 10.3.
Rear:  on the rear bumper centre, 5 cm up, USB hub port 10.2.4.
Mapping checked 2026-12-09 by walking rear -> front -> rear past the robot (the first guess was swapped).
Topics: /mmwave_radar_front/presence, /mmwave_radar_rear/presence (+ presence_changed).
"""
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node

USB_PATH = '/dev/serial/by-path/pci-0000:00:14.0-usb-0:{}:1.0-port0'
RADARS = {
    'front': USB_PATH.format('10.3'),
    'rear': USB_PATH.format('10.2.4'),
}


def generate_launch_description() -> LaunchDescription:
    default_params = os.path.join(
        get_package_share_directory('tetra_mmwave_radar'), 'config', 'mmwave_radar.yaml')
    actions = [DeclareLaunchArgument('params_file', default_value=default_params)]
    for side, default_port in RADARS.items():
        actions.append(DeclareLaunchArgument(f'{side}_port', default_value=default_port))
        actions.append(Node(
            package='tetra_mmwave_radar',
            executable='mmwave_radar_node',
            name=f'mmwave_radar_{side}',
            output='screen',
            parameters=[LaunchConfiguration('params_file'),
                        {'port': LaunchConfiguration(f'{side}_port'),
                         'frame_id': f'mmwave_radar_{side}_link'}],
        ))
    return LaunchDescription(actions)
