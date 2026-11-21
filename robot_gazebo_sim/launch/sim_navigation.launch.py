#!/usr/bin/env python3

import os
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription, OpaqueFunction, SetLaunchConfiguration
from launch.conditions import IfCondition, UnlessCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution, Command
from launch_ros.actions import Node
from ament_index_python.packages import get_package_share_directory
from launch_ros.substitutions import FindPackageShare

def _resolve_map_file(context):
    """
    싱글관제는 지도를 TETRA_MAPS_DIR(persistent/maps)에 저장하고, 이 런치를 그 환경 변수와 함께 띄운다.
    거기에 map_name 이 있으면 그것을, 없으면 예전처럼 tetra_navigation2 패키지에 든 지도를 쓴다.
    예전에는 패키지 지도만 봐서 시뮬레이션에서 만든 지도나 관제가 보낸 지도로 Nav2 를 새로 띄우면 지도를 못 찾았다.
    (실로봇 런치 tetra_navigation_<model>.launch.py 도 TETRA_MAPS_DIR 를 읽는다)
    """
    map_name = LaunchConfiguration('map_name').perform(context)
    maps_dir = os.environ.get('TETRA_MAPS_DIR', '')
    persistent_map = os.path.join(maps_dir, map_name) if maps_dir else ''
    if persistent_map and os.path.isfile(persistent_map):
        map_file = persistent_map
    else:
        map_file = os.path.join(get_package_share_directory('tetra_navigation2'), 'maps', map_name)
    return [SetLaunchConfiguration('map_file', map_file)]


def generate_launch_description():

    # Launch arguments
    use_sim_time_arg = DeclareLaunchArgument(
        'use_sim_time', 
        default_value='true',
        description='Flag to enable use_sim_time for simulation'
    )

    map_name_arg = DeclareLaunchArgument(
        'map_name', 
        default_value='office.yaml',
        description='Name of the map file to use'
    )

    # For simulation, we'll use SLAM instead of localization by default
    slam_launch_arg = DeclareLaunchArgument(
        'slam', 
        default_value='true',
        description='Whether to run SLAM'
    )

    # Path to the Slam Toolbox launch file
    slam_toolbox_launch_path = os.path.join(
        get_package_share_directory('slam_toolbox'),
        'launch',
        'online_async_launch.py'
    )

    nav2_navigation_launch_path = os.path.join(
        get_package_share_directory('tetra_navigation2'),
        'launch',
        'navigation_launch.py'
    )

    nav2_localization_launch_path = os.path.join(
        get_package_share_directory('tetra_navigation2'),
        'launch',
        'localization_launch.py'
    )

    slam_params_path = PathJoinSubstitution([
        FindPackageShare('robot_gazebo_sim'),
        'params',
        'slam_toolbox_sim.yaml'
    ])

    localization_params_path = PathJoinSubstitution([
        FindPackageShare('robot_gazebo_sim'),
        'params',
        'amcl_localization_sim.yaml'
    ])

    navigation_params_path = PathJoinSubstitution([
        FindPackageShare('robot_gazebo_sim'),
        'params',
        'navigation_sim.yaml'
    ])

    # _resolve_map_file 이 정한 지도 경로 (아래 OpaqueFunction 이 include 보다 먼저 돈다)
    map_file_path = LaunchConfiguration('map_file')

    # SLAM launch (for simulation)
    slam_launch = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(slam_toolbox_launch_path),
        condition=IfCondition(LaunchConfiguration('slam')),
        launch_arguments={
            'use_sim_time': LaunchConfiguration('use_sim_time'),
            'slam_params_file': slam_params_path,
        }.items()
    )

    # Localization launch (when not using SLAM)
    localization_launch = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(nav2_localization_launch_path),
        condition=UnlessCondition(LaunchConfiguration('slam')),
        launch_arguments={
                'use_sim_time': LaunchConfiguration('use_sim_time'),
                'params_file': localization_params_path,
                'map': map_file_path,
        }.items()
    )

    navigation_launch = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(nav2_navigation_launch_path),
        launch_arguments={
                'use_sim_time': LaunchConfiguration('use_sim_time'),
                'params_file': navigation_params_path,
                'map': map_file_path,
        }.items()
    )

    return LaunchDescription([
        use_sim_time_arg,
        map_name_arg,
        slam_launch_arg,
        OpaqueFunction(function=_resolve_map_file),
        slam_launch,
        localization_launch,
        navigation_launch
    ])