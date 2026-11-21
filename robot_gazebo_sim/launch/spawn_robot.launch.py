#!/usr/bin/env python3
"""
로봇 한 대를 Gazebo 에 넣고, 그 로봇의 ROS 노드를 로봇마다 다른 ROS 도메인(ROS_DOMAIN_ID)에서 띄운다.

여러 대를 한 Gazebo 에 넣을 때 이름 공간(/robot1/…)으로 나누면 싱글관제와 싱글관제가 띄우는 SLAM·Nav2 런치가
모두 그 이름 공간을 알아야 한다. 그런데 이들은 실로봇처럼 이름 공간 없이(루트 이름으로) 동작한다.
그래서 로봇마다 ROS 도메인을 나누고, 그 안에서는 실로봇과 같은 /scan · /odom · /tf · /cmd_vel 을 쓴다.
싱글관제도 같은 ROS_DOMAIN_ID 로 띄우면(start_all_simulation.sh) 자기 로봇만 보고, 다른 로봇과 이름이 겹치지 않는다.
Gazebo 쪽 토픽은 도메인과 상관없이 하나라서 /model/<로봇 이름>/… 으로 나눈다 (tetra_gazebo.xacro 의 topic_prefix).
"""

from ament_index_python.packages import PackageNotFoundError, get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import Command, EnvironmentVariable, LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue
from launch_ros.substitutions import FindPackageShare


def _has_package(name):
    try:
        get_package_share_directory(name)
        return True
    except PackageNotFoundError:
        return False


def generate_launch_description():
    use_sim_time = LaunchConfiguration('use_sim_time')
    robot_name = LaunchConfiguration('robot_name')
    robot_model = LaunchConfiguration('robot_model')
    bridge_port = LaunchConfiguration('bridge_port')
    # 이 로봇의 노드는 모두 이 도메인에서 돈다. 싱글관제와 싱글관제가 띄우는 SLAM·Nav2 도 같은 값을 쓴다
    robot_env = {'ROS_DOMAIN_ID': LaunchConfiguration('ros_domain_id')}
    # Gazebo 쪽 토픽 접두사 (/model/robot1/…). ROS 쪽은 도메인으로 나뉘므로 루트 이름으로 바꿔 낸다
    model_topic = ['/model/', robot_name]

    arguments = [
        DeclareLaunchArgument('use_sim_time', default_value='true'),
        DeclareLaunchArgument('robot_name', default_value='robot1'),
        DeclareLaunchArgument('robot_model', default_value='m'),
        DeclareLaunchArgument('x_pose', default_value='4.35'),
        DeclareLaunchArgument('y_pose', default_value='0.0'),
        DeclareLaunchArgument('z_pose', default_value='0.0'),
        DeclareLaunchArgument('roll', default_value='0.0'),
        DeclareLaunchArgument('pitch', default_value='0.0'),
        DeclareLaunchArgument('yaw', default_value='3.14159'),
        DeclareLaunchArgument('bridge_port', default_value='9090'),
        DeclareLaunchArgument(
            'ros_domain_id',
            default_value=EnvironmentVariable('ROS_DOMAIN_ID', default_value='0'),
            description='이 로봇의 ROS 노드를 띄울 ROS_DOMAIN_ID. 이 로봇의 싱글관제도 같은 값으로 띄운다 (빼면 지금 환경 값)',
        ),
    ]

    robot_description = ParameterValue(
        Command([
            'xacro ',
            PathJoinSubstitution([FindPackageShare('robot_gazebo_sim'), 'urdf', 'tetra_gazebo.xacro']),
            ' robot_model:=', robot_model,
            ' robot_name:=', robot_name,
            ' topic_prefix:=/model/', robot_name,
        ]),
        value_type=str,
    )

    robot_state_publisher = Node(
        package='robot_state_publisher',
        executable='robot_state_publisher',
        name='robot_state_publisher',
        output='screen',
        additional_env=robot_env,
        parameters=[{'use_sim_time': use_sim_time, 'robot_description': robot_description}],
    )

    # 같은 도메인의 /robot_description 을 읽어 Gazebo 에 모델 <robot_name> 으로 넣는다
    spawn_robot = Node(
        package='ros_gz_sim',
        executable='create',
        output='screen',
        additional_env=robot_env,
        arguments=[
            '-name', robot_name,
            '-topic', 'robot_description',
            '-x', LaunchConfiguration('x_pose'),
            '-y', LaunchConfiguration('y_pose'),
            '-z', LaunchConfiguration('z_pose'),
            '-R', LaunchConfiguration('roll'),
            '-P', LaunchConfiguration('pitch'),
            '-Y', LaunchConfiguration('yaw'),
        ],
        parameters=[{'use_sim_time': use_sim_time}],
    )

    # ros_gz_bridge 방향: ] 는 ROS → Gazebo, [ 는 Gazebo → ROS, @ 는 양쪽
    ros_gz_bridge = Node(
        package='ros_gz_bridge',
        executable='parameter_bridge',
        name='ros_gz_bridge',
        output='screen',
        additional_env=robot_env,
        arguments=[
            # 수동 조종: 싱글관제는 조그를 /cmd_vel 과 /cmd_vel_manual 로 함께 낸다
            [*model_topic, '/cmd_vel@geometry_msgs/msg/Twist]gz.msgs.Twist'],
            [*model_topic, '/odometry@nav_msgs/msg/Odometry[gz.msgs.Odometry'],
            # DiffDrive 의 odom → base_footprint. 이것이 없으면 SLAM·AMCL·costmap 이 스캔을 놓을 곳이 없다
            [*model_topic, '/tf@tf2_msgs/msg/TFMessage[gz.msgs.Pose_V'],
            [*model_topic, '/scan@sensor_msgs/msg/LaserScan[gz.msgs.LaserScan'],
            [*model_topic, '/imu@sensor_msgs/msg/Imu[gz.msgs.IMU'],
            [*model_topic, '/camera/image_raw@sensor_msgs/msg/Image[gz.msgs.Image'],
            [*model_topic, '/joint_states@sensor_msgs/msg/JointState[gz.msgs.Model'],
            # 시계는 Gazebo → ROS 한 방향만 (도메인마다 브리지가 하나씩 낸다)
            '/clock@rosgraph_msgs/msg/Clock[gz.msgs.Clock',
        ],
        remappings=[
            ([*model_topic, '/cmd_vel'], '/cmd_vel'),
            ([*model_topic, '/odometry'], '/odom'),
            ([*model_topic, '/tf'], '/tf'),
            ([*model_topic, '/scan'], '/scan'),
            ([*model_topic, '/imu'], '/imu'),
            ([*model_topic, '/camera/image_raw'], '/camera/image_raw'),
            ([*model_topic, '/joint_states'], '/joint_states'),
        ],
        parameters=[{'use_sim_time': use_sim_time}],
    )

    # Nav2 최종 출력(collision_monitor·docking_server → /cmd_vel_nav2)도 같은 Gazebo 바퀴로 보낸다.
    # 실로봇의 바퀴 드라이버가 /cmd_vel_nav2 와 수동 조종을 함께 받는 것과 같다.
    # 한 브리지 안에서는 Gazebo 토픽 하나를 ROS 이름 둘로 나눌 수 없어 브리지를 하나 더 둔다
    nav_cmd_bridge = Node(
        package='ros_gz_bridge',
        executable='parameter_bridge',
        name='ros_gz_bridge_nav_cmd',
        output='screen',
        additional_env=robot_env,
        arguments=[[*model_topic, '/cmd_vel@geometry_msgs/msg/Twist]gz.msgs.Twist']],
        remappings=[([*model_topic, '/cmd_vel'], '/cmd_vel_nav2')],
        parameters=[{'use_sim_time': use_sim_time}],
    )

    rosbridge_server = Node(
        package='rosbridge_server',
        executable='rosbridge_websocket',
        name='rosbridge_websocket',
        output='screen',
        additional_env=robot_env,
        parameters=[{'port': bridge_port}, {'use_sim_time': use_sim_time}],
    )

    # 배터리·도킹·전원 흉내. 싱글관제가 루트 이름(/tetra_battery, /docking_status …)으로 구독한다
    sim_power_docking_manager = Node(
        package='robot_gazebo_sim',
        executable='sim_power_docking_manager.py',
        name='sim_power_docking_manager',
        output='screen',
        additional_env=robot_env,
        parameters=[{
            'use_sim_time': use_sim_time,
            'odom_topic': 'odom',
            # /odom 은 놓인 자리에서 0 으로 시작한다. 충전기 판정용으로 world 자세를 알려 준다
            'spawn_x': ParameterValue(LaunchConfiguration('x_pose'), value_type=float),
            'spawn_y': ParameterValue(LaunchConfiguration('y_pose'), value_type=float),
            'spawn_yaw': ParameterValue(LaunchConfiguration('yaw'), value_type=float),
        }],
    )

    nodes = [robot_state_publisher, spawn_robot, ros_gz_bridge, nav_cmd_bridge, rosbridge_server, sim_power_docking_manager]

    # 싱글관제는 로봇 위치를 /footprint 로만 받는다. 실로봇은 tetra_bringup 이 TF 로 이것을 내므로 같은 노드를 쓴다
    if _has_package('tetra_bringup'):
        nodes.append(Node(
            package='tetra_bringup',
            executable='robot_pose_publisher.py',
            name='robot_pose_publisher',
            output='screen',
            additional_env=robot_env,
            parameters=[{'use_sim_time': use_sim_time}],
        ))

    return LaunchDescription(arguments + nodes)
