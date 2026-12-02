#!/usr/bin/env python3

import os
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, ExecuteProcess, IncludeLaunchDescription, SetEnvironmentVariable
from launch.conditions import IfCondition, LaunchConfigurationNotEquals
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution, Command
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue
from launch_ros.substitutions import FindPackageShare
from ament_index_python.packages import get_package_share_directory

def generate_launch_description():
    
    # Get package paths
    robot_gazebo_sim_path = get_package_share_directory('robot_gazebo_sim')
    try:
        tetra_description_path = get_package_share_directory('tetra_description')
    except Exception:
        tetra_description_path = ''
    
    # Set Gazebo resource path to find meshes
    install_base = os.path.dirname(os.path.dirname(robot_gazebo_sim_path))  # .../install
    pkg_parent = os.path.dirname(robot_gazebo_sim_path)  # .../install/robot_gazebo_sim/share
    
    resource_paths = [
        install_base,
        pkg_parent,
        robot_gazebo_sim_path,
        os.path.join(robot_gazebo_sim_path, 'models'),
    ]
    if tetra_description_path:
        resource_paths.append(tetra_description_path)
        resource_paths.append(os.path.dirname(tetra_description_path))
    if os.environ.get('GZ_SIM_RESOURCE_PATH'):
        resource_paths.append(os.environ.get('GZ_SIM_RESOURCE_PATH'))

    res_path_str = ':'.join(resource_paths)
    gz_resource_path = SetEnvironmentVariable(
        name='GZ_SIM_RESOURCE_PATH',
        value=res_path_str
    )
    sdf_resource_path = SetEnvironmentVariable(
        name='SDF_PATH',
        value=res_path_str
    )
    ign_resource_path = SetEnvironmentVariable(
        name='IGN_GAZEBO_RESOURCE_PATH',
        value=res_path_str
    )

    # Launch arguments
    use_sim_time_arg = DeclareLaunchArgument(
        'use_sim_time', 
        default_value='true',
        description='Use simulation time if true'
    )

    robot_model_arg = DeclareLaunchArgument(
        'robot_model',
        default_value='m',
        description='TETRA robot model (m, h, edu, mh, s, sm)'
    )

    world_file_arg = DeclareLaunchArgument(
        'world_file',
        default_value=PathJoinSubstitution([
            FindPackageShare('robot_gazebo_sim'),
            'worlds',
            'tetra_office.sdf'
        ]),
        description='Path to the Gazebo world file'
    )

    robot_name_arg = DeclareLaunchArgument(
        'robot_name',
        default_value='robot',
        description='Name of the robot'
    )

    x_pose_arg = DeclareLaunchArgument(
        'x_pose',
        default_value='4.35',
        description='X position of the robot (default: docked at charging station)'
    )

    y_pose_arg = DeclareLaunchArgument(
        'y_pose',
        default_value='0.0',
        description='Y position of the robot'
    )

    z_pose_arg = DeclareLaunchArgument(
        'z_pose',
        default_value='0.0',
        description='Z position of base_footprint (0 = on ground, internal URDF offsets handle wheel contact)'
    )

    roll_arg = DeclareLaunchArgument(
        'roll',
        default_value='0.0',
        description='Roll angle of the robot (rotation around X axis)'
    )

    pitch_arg = DeclareLaunchArgument(
        'pitch',
        default_value='0.0',
        description='Pitch angle of the robot (rotation around Y axis)'
    )

    yaw_arg = DeclareLaunchArgument(
        'yaw',
        default_value='3.14159',
        description='Yaw angle of the robot (rotation around Z axis)'
    )

    # Robot state publisher
    robot_state_publisher = Node(
        package='robot_state_publisher',
        executable='robot_state_publisher',
        name='robot_state_publisher',
        output='screen',
        parameters=[{
            'use_sim_time': LaunchConfiguration('use_sim_time'),
            # 문자열로 감싼다. 그대로 넘기면 launch_ros 가 URDF 를 YAML 로 읽으려 해 주석의 ': ' 에서 막힌다 (EDU)
            'robot_description': ParameterValue(Command([
                'xacro ',
                PathJoinSubstitution([
                    FindPackageShare('robot_gazebo_sim'),
                    'urdf',
                    'tetra_gazebo.xacro'
                ]),
                ' robot_model:=',
                LaunchConfiguration('robot_model'),
                ' robot_name:=',
                LaunchConfiguration('robot_name'),
            ]), value_type=str)
        }]
    )

    # Note: joint_state_publisher is NOT needed for Gazebo simulation
    # Gazebo's JointStatePublisher plugin already publishes joint states
    # and ros_gz_bridge forwards them to ROS2

    # Gazebo launch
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

    # Spawn robot
    spawn_robot = Node(
        package='ros_gz_sim',
        executable='create',
        arguments=[
            '-name', LaunchConfiguration('robot_name'),
            '-topic', 'robot_description',
            '-x', LaunchConfiguration('x_pose'),
            '-y', LaunchConfiguration('y_pose'),
            '-z', LaunchConfiguration('z_pose'),
            '-R', LaunchConfiguration('roll'),
            '-P', LaunchConfiguration('pitch'),
            '-Y', LaunchConfiguration('yaw')
        ],
        output='screen',
        parameters=[{
            'use_sim_time': LaunchConfiguration('use_sim_time')
        }]
    )

    # ROS-Gazebo bridge for common topics
    ros_gz_bridge = Node(
        package='ros_gz_bridge',
        executable='parameter_bridge',
        arguments=[
            '/tf@tf2_msgs/msg/TFMessage@ignition.msgs.Pose_V',
            '/tf_static@tf2_msgs/msg/TFMessage@ignition.msgs.Pose_V',
            # cmd_vel: Bidirectional (use ] for bidirectional bridge)
            '/model/robot/cmd_vel@geometry_msgs/msg/Twist]ignition.msgs.Twist',
            # All others: Gazebo -> ROS (use @ for unidirectional Gazebo to ROS)
            '/model/robot/odometry@nav_msgs/msg/Odometry@ignition.msgs.Odometry',
            '/scan@sensor_msgs/msg/LaserScan@ignition.msgs.LaserScan',
            #'/scan2@sensor_msgs/msg/LaserScan@ignition.msgs.LaserScan',
            '/imu@sensor_msgs/msg/Imu@ignition.msgs.IMU',
            '/camera/image_raw@sensor_msgs/msg/Image@ignition.msgs.Image',
            '/camera/color/image_raw@sensor_msgs/msg/Image@ignition.msgs.Image',
            '/camera/depth/image_rect_raw@sensor_msgs/msg/Image@ignition.msgs.Image',
            '/joint_states@sensor_msgs/msg/JointState@ignition.msgs.Model',
            '/clock@rosgraph_msgs/msg/Clock@ignition.msgs.Clock'
        ],
        remappings=[
            ('/model/robot/odometry', '/odom'),
            ('/model/robot/cmd_vel', '/cmd_vel')
        ],
        output='screen',
        parameters=[{
            'use_sim_time': LaunchConfiguration('use_sim_time')
        }]
    )

    # Nav2 최종 출력(/cmd_vel_nav2: navigation_sim.yaml 의 collision_monitor 출력과 docking_server 출력)도 바퀴로 보낸다.
    # 실로봇 바퀴 드라이버처럼 수동 조종(/cmd_vel)과 함께 받는다. 한 브리지 안에서는 같은 Gazebo 토픽을
    # ROS 이름 둘로 나눌 수 없어 브리지를 하나 더 둔다
    nav_cmd_bridge = Node(
        package='ros_gz_bridge',
        executable='parameter_bridge',
        name='ros_gz_bridge_nav_cmd',
        arguments=['/model/robot/cmd_vel@geometry_msgs/msg/Twist]ignition.msgs.Twist'],
        remappings=[('/model/robot/cmd_vel', '/cmd_vel_nav2')],
        output='screen',
        parameters=[{
            'use_sim_time': LaunchConfiguration('use_sim_time')
        }]
    )

    # Fake IMU publisher (사용 시 활성화)
    fake_imu_publisher = Node(
        package='robot_gazebo_sim',
        executable='fake_imu_publisher.py',
        name='fake_imu_publisher',
        output='screen',
        parameters=[{
            'use_sim_time': LaunchConfiguration('use_sim_time')
        }],
        condition=LaunchConfigurationNotEquals('use_fake_imu', 'false')
    )

    # Simulation Power & Docking Manager (배터리 시뮬레이션 및 도킹 상태/전원 토픽 실시간 발행)
    sim_power_docking_manager = Node(
        package='robot_gazebo_sim',
        executable='sim_power_docking_manager.py',
        name='sim_power_docking_manager',
        output='screen',
        parameters=[{
            'use_sim_time': LaunchConfiguration('use_sim_time'),
            'odom_topic': 'odom',
            # /odom 은 놓인 자리에서 0 으로 시작한다. 충전기 판정용 world 자세
            'spawn_x': ParameterValue(LaunchConfiguration('x_pose'), value_type=float),
            'spawn_y': ParameterValue(LaunchConfiguration('y_pose'), value_type=float),
            'spawn_yaw': ParameterValue(LaunchConfiguration('yaw'), value_type=float),
        }]
    )

    return LaunchDescription([
        # Set environment variables first
        gz_resource_path,
        sdf_resource_path,
        ign_resource_path,
        
        # Launch arguments
        use_sim_time_arg,
        robot_model_arg,
        world_file_arg,
        robot_name_arg,
        x_pose_arg,
        y_pose_arg,
        z_pose_arg,
        roll_arg,
        pitch_arg,
        yaw_arg,
        DeclareLaunchArgument(
            'use_fake_imu',
            default_value='false',
            description='Use fake IMU publisher if Gazebo IMU does not work'
        ),
        
        # Nodes and processes
        gazebo_launch,
        robot_state_publisher,
        # joint_state_publisher removed - Gazebo plugin handles this
        spawn_robot,
        ros_gz_bridge,
        # use_fake_imu:=true 일 때만 뜬다 (README 문제 해결). 예전에는 주석 처리돼 인자를 줘도 뜨지 않았다
        fake_imu_publisher,
        nav_cmd_bridge,
        sim_power_docking_manager,
    ])