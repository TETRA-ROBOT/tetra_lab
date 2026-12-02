#!/usr/bin/env python3
"""
한 Gazebo 에 TETRA 두 대를 넣는다. 로봇마다 ROS 노드를 다른 ROS 도메인(robotN_domain)에서 띄우므로
그 로봇의 싱글관제도 같은 ROS_DOMAIN_ID 로 띄워야 한다 (scripts/start_all_simulation.sh 가 맞춰 띄운다).
자세한 이유는 spawn_robot.launch.py 맨 위 설명.
"""

import os
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription, SetEnvironmentVariable
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.substitutions import FindPackageShare

def generate_launch_description():
    robot_gazebo_sim_path = get_package_share_directory('robot_gazebo_sim')
    try:
        tetra_description_path = get_package_share_directory('tetra_description')
    except Exception:
        tetra_description_path = ''

    # Gazebo resource paths
    install_base = os.path.dirname(os.path.dirname(robot_gazebo_sim_path))
    pkg_parent = os.path.dirname(robot_gazebo_sim_path)

    resource_paths = [
        install_base,
        pkg_parent,
        robot_gazebo_sim_path,
        # world 의 model://charging_station 을 찾는 곳 (gazebo_sim.launch.py 와 같게)
        os.path.join(robot_gazebo_sim_path, 'models'),
    ]
    if tetra_description_path:
        resource_paths.append(tetra_description_path)
        resource_paths.append(os.path.dirname(tetra_description_path))
    if os.environ.get('GZ_SIM_RESOURCE_PATH'):
        resource_paths.append(os.environ.get('GZ_SIM_RESOURCE_PATH'))

    gz_resource_path = SetEnvironmentVariable(
        name='GZ_SIM_RESOURCE_PATH',
        value=':'.join(resource_paths)
    )

    # Common Launch Arguments
    use_sim_time_arg = DeclareLaunchArgument('use_sim_time', default_value='true')
    world_file_arg = DeclareLaunchArgument(
        'world_file',
        default_value=PathJoinSubstitution([
            FindPackageShare('robot_gazebo_sim'),
            'worlds',
            'tetra_office.sdf'
        ]),
        description='Path to Gazebo world file'
    )

    # Robot 1 Config
    robot1_name_arg = DeclareLaunchArgument('robot1_name', default_value='robot1')
    robot1_model_arg = DeclareLaunchArgument('robot1_model', default_value='m')
    robot1_x_arg = DeclareLaunchArgument('robot1_x', default_value='0.0')
    robot1_y_arg = DeclareLaunchArgument('robot1_y', default_value='0.0')
    robot1_yaw_arg = DeclareLaunchArgument('robot1_yaw', default_value='0.0')
    robot1_port_arg = DeclareLaunchArgument('robot1_port', default_value='9090')
    robot1_domain_arg = DeclareLaunchArgument('robot1_domain', default_value='11',
                                              description='robot1 의 ROS_DOMAIN_ID (robot1 싱글관제도 같은 값)')

    # Robot 2 Config
    robot2_name_arg = DeclareLaunchArgument('robot2_name', default_value='robot2')
    # EDU 는 tetra_description 에서 바퀴 관절이 고정(fixed)이라 Gazebo 에서 움직이지 못한다. 기본은 m
    robot2_model_arg = DeclareLaunchArgument('robot2_model', default_value='m')
    robot2_x_arg = DeclareLaunchArgument('robot2_x', default_value='2.0')
    robot2_y_arg = DeclareLaunchArgument('robot2_y', default_value='1.0')
    robot2_yaw_arg = DeclareLaunchArgument('robot2_yaw', default_value='0.0')
    robot2_port_arg = DeclareLaunchArgument('robot2_port', default_value='9091')
    robot2_domain_arg = DeclareLaunchArgument('robot2_domain', default_value='12',
                                              description='robot2 의 ROS_DOMAIN_ID (robot2 싱글관제도 같은 값)')

    # Launch Gazebo Simulator
    gazebo_launch = IncludeLaunchDescription(
        PythonLaunchDescriptionSource([
            PathJoinSubstitution([
                FindPackageShare('ros_gz_sim'),
                'launch',
                'gz_sim.launch.py'
            ])
        ]),
        launch_arguments={
            'gz_args': ['-r -v 4 ', LaunchConfiguration('world_file')],
            'on_exit_shutdown': 'true'
        }.items()
    )

    # Spawn Robot 1
    spawn_robot1 = IncludeLaunchDescription(
        PythonLaunchDescriptionSource([
            PathJoinSubstitution([
                FindPackageShare('robot_gazebo_sim'),
                'launch',
                'spawn_robot.launch.py'
            ])
        ]),
        launch_arguments={
            'use_sim_time': LaunchConfiguration('use_sim_time'),
            'robot_name': LaunchConfiguration('robot1_name'),
            'robot_model': LaunchConfiguration('robot1_model'),
            'x_pose': LaunchConfiguration('robot1_x'),
            'y_pose': LaunchConfiguration('robot1_y'),
            'yaw': LaunchConfiguration('robot1_yaw'),
            'bridge_port': LaunchConfiguration('robot1_port'),
            'ros_domain_id': LaunchConfiguration('robot1_domain'),
        }.items()
    )

    # Spawn Robot 2
    spawn_robot2 = IncludeLaunchDescription(
        PythonLaunchDescriptionSource([
            PathJoinSubstitution([
                FindPackageShare('robot_gazebo_sim'),
                'launch',
                'spawn_robot.launch.py'
            ])
        ]),
        launch_arguments={
            'use_sim_time': LaunchConfiguration('use_sim_time'),
            'robot_name': LaunchConfiguration('robot2_name'),
            'robot_model': LaunchConfiguration('robot2_model'),
            'x_pose': LaunchConfiguration('robot2_x'),
            'y_pose': LaunchConfiguration('robot2_y'),
            'yaw': LaunchConfiguration('robot2_yaw'),
            'bridge_port': LaunchConfiguration('robot2_port'),
            'ros_domain_id': LaunchConfiguration('robot2_domain'),
        }.items()
    )

    return LaunchDescription([
        gz_resource_path,
        use_sim_time_arg,
        world_file_arg,

        robot1_name_arg,
        robot1_model_arg,
        robot1_x_arg,
        robot1_y_arg,
        robot1_yaw_arg,
        robot1_port_arg,
        robot1_domain_arg,

        robot2_name_arg,
        robot2_model_arg,
        robot2_x_arg,
        robot2_y_arg,
        robot2_yaw_arg,
        robot2_port_arg,
        robot2_domain_arg,

        gazebo_launch,
        spawn_robot1,
        spawn_robot2
    ])
