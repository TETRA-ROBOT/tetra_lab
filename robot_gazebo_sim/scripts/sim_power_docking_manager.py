#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
sim_power_docking_manager.py

Gazebo 시뮬레이션 환경에서 로봇과 충전스테이션 간의 물리적 접촉/근접 상태를 실시간 감지하여,
실제 하드웨어(tetra_power_driver)와 동일한 배터리, 전원, IMU, 센서 및 도킹 관련 ROS2 토픽과 서비스를 제공합니다.

발행 토픽:
- /docking_status (std_msgs/msg/Int32): 2 (도킹/충전 중), 1 (도킹 해제/일반 상태)
- /tetra_battery (std_msgs/msg/Int32): 배터리 잔량 (0~100%)
- /battery_voltage (std_msgs/msg/Float64): 배터리 전압 (V)
- /battery_current (std_msgs/msg/Float64): 충/방전 전류 (A)
- /power_status (std_msgs/msg/Int32): 전원 보드 상태 (1)
- /euler_roll (std_msgs/msg/Float64): 로봇 Roll 각도 (degree)
- /euler_pitch (std_msgs/msg/Float64): 로봇 Pitch 각도 (degree)
- /euler_yaw (std_msgs/msg/Float64): 로봇 Yaw 각도 (degree)
- /bumper_data (std_msgs/msg/Int32): 범퍼 센서 상태 (0: 정상, 1: 충돌)
- /emg_state (std_msgs/msg/Int32): 비상 정지 상태 (0: 정상, 1: EMG)
- /servo_state (std_msgs/msg/Int32): 모터 서보 상태 (1: ON, 2: OFF)

제공 서비스:
- power_data_read_cmd (interfaces/srv/PowerDataRead): 실시간 전원 모듈 데이터 응답
- power_adc_read_cmd (interfaces/srv/PowerAdcRead): 아날로그 ADC 전압 응답
"""

import math
import rclpy
from rclpy.node import Node
from rcl_interfaces.msg import SetParametersResult

from std_msgs.msg import Int32, Float64
from nav_msgs.msg import Odometry
from geometry_msgs.msg import PoseStamped
from interfaces.srv import PowerDataRead, PowerAdcRead


class SimPowerDockingManager(Node):
    def __init__(self):
        super().__init__('sim_power_docking_manager')

        # ── 파라미터 선언 ──
        if not self.has_parameter('use_sim_time'):
            self.declare_parameter('use_sim_time', True)
        self.declare_parameter('odom_topic', 'odom')
        self.declare_parameter('initial_battery', 75.0)             # 초기 배터리 (%)
        self.declare_parameter('charge_rate_pct_per_sec', 0.5)      # 도킹 시 초당 충전율 (%/s)
        self.declare_parameter('discharge_rate_pct_per_sec', 0.05)  # 일반 주행 시 초당 방전율 (%/s)
        self.declare_parameter('dock_dist_thresh', 0.35)            # 도킹 판정 거리 임계값 (m)
        self.declare_parameter('undock_dist_thresh', 0.45)          # 도킹 해제 거리 임계값 (m)
        self.declare_parameter('dock_angle_thresh_deg', 50.0)       # 도킹 대향 각도 허용 오차 (도)

        # 기본 충전스테이션 위치 목록 (tetra_office.sdf 기본 위치)
        # tetra_office.sdf 에 실제로 놓인 충전기는 하나뿐이다 (예전 목록의 (3.0, 0) 은 월드에 없어 그 자리를 지나면 충전 중으로 보였다)
        self.declare_parameter('stations_x', [4.8])
        self.declare_parameter('stations_y', [0.0])
        self.declare_parameter('stations_yaw', [3.14159])
        # 로봇을 놓은 world 자세. /odom 은 이 자리에서 0 으로 시작하므로 충전기(world 좌표)와 비교하기 전에 더한다
        self.declare_parameter('spawn_x', 0.0)
        self.declare_parameter('spawn_y', 0.0)
        self.declare_parameter('spawn_yaw', 0.0)

        # ── 파라미터 로드 ──
        self.odom_topic = self.get_parameter('odom_topic').value
        self.battery_pct = float(self.get_parameter('initial_battery').value)
        self.charge_rate = float(self.get_parameter('charge_rate_pct_per_sec').value)
        self.discharge_rate = float(self.get_parameter('discharge_rate_pct_per_sec').value)
        self.dock_dist_thresh = float(self.get_parameter('dock_dist_thresh').value)
        self.undock_dist_thresh = float(self.get_parameter('undock_dist_thresh').value)
        self.dock_angle_thresh = math.radians(self.get_parameter('dock_angle_thresh_deg').value)

        st_x = self.get_parameter('stations_x').value
        st_y = self.get_parameter('stations_y').value
        st_yaw = self.get_parameter('stations_yaw').value
        self.stations = list(zip(st_x, st_y, st_yaw))
        self.spawn_x = float(self.get_parameter('spawn_x').value)
        self.spawn_y = float(self.get_parameter('spawn_y').value)
        self.spawn_yaw = float(self.get_parameter('spawn_yaw').value)

        # 파라미터 동적 변경 콜백 등록
        self.add_on_set_parameters_callback(self._on_parameters_change)

        # ── 상태 변수 ──
        self.robot_x = 4.35
        self.robot_y = 0.0
        self.robot_yaw = math.pi
        self.robot_roll_deg = 0.0
        self.robot_pitch_deg = 0.0
        self.robot_yaw_deg = 180.0
        self.is_docked = True  # 충전스테이션 도킹 상태로 시작
        self.last_update_time = self.get_clock().now()
        self.is_moving = False

        # ── Publishers ──
        self.docking_status_pub = self.create_publisher(Int32, 'docking_status', 10)
        self.tetra_battery_pub = self.create_publisher(Int32, 'tetra_battery', 10)
        self.battery_voltage_pub = self.create_publisher(Float64, 'battery_voltage', 10)
        self.battery_current_pub = self.create_publisher(Float64, 'battery_current', 10)
        self.power_status_pub = self.create_publisher(Int32, 'power_status', 10)

        self.euler_roll_pub = self.create_publisher(Float64, 'euler_roll', 10)
        self.euler_pitch_pub = self.create_publisher(Float64, 'euler_pitch', 10)
        self.euler_yaw_pub = self.create_publisher(Float64, 'euler_yaw', 10)

        self.bumper_pub = self.create_publisher(Int32, 'bumper_data', 10)
        self.emg_pub = self.create_publisher(Int32, 'emg_state', 10)
        self.servo_pub = self.create_publisher(Int32, 'servo_state', 10)

        # ── Subscribers ──
        self.odom_sub = self.create_subscription(
            Odometry, self.odom_topic, self._odom_callback, 10)
        
        # 동적 충전스테이션 위치 등록 토픽 (추가 스테이션 스폰 시)
        self.station_pose_sub = self.create_subscription(
            PoseStamped, 'add_charging_station_pose', self._add_station_callback, 10)

        # ── Services ──
        self.power_data_srv = self.create_service(
            PowerDataRead, 'power_data_read_cmd', self._power_data_callback)
        self.power_adc_srv = self.create_service(
            PowerAdcRead, 'power_adc_read_cmd', self._power_adc_callback)

        # ── 10Hz 타이머 (상태 갱신 및 토픽 발행) ──
        self.timer = self.create_timer(0.1, self._update_and_publish)

        self.get_logger().info(
            f'SimPowerDockingManager started | Initial Battery: {self.battery_pct:.1f}% | '
            f'Initial Docked: {self.is_docked} | Stations count: {len(self.stations)}')

    def _on_parameters_change(self, params):
        for param in params:
            if param.name == 'discharge_rate_pct_per_sec':
                self.discharge_rate = float(param.value)
                self.get_logger().info(f'Updated discharge_rate: {self.discharge_rate} %/s')
            elif param.name == 'charge_rate_pct_per_sec':
                self.charge_rate = float(param.value)
                self.get_logger().info(f'Updated charge_rate: {self.charge_rate} %/s')
            elif param.name == 'initial_battery':
                self.battery_pct = float(param.value)
                self.get_logger().info(f'Updated battery_pct: {self.battery_pct} %')
        return SetParametersResult(successful=True)

    def _odom_callback(self, msg: Odometry):
        odom_x = msg.pose.pose.position.x
        odom_y = msg.pose.pose.position.y

        # Quaternion to Roll, Pitch, Yaw
        q = msg.pose.pose.orientation
        
        # Roll (x-axis rotation)
        sinr_cosp = 2.0 * (q.w * q.x + q.y * q.z)
        cosr_cosp = 1.0 - 2.0 * (q.x * q.x + q.y * q.y)
        roll = math.atan2(sinr_cosp, cosr_cosp)

        # Pitch (y-axis rotation)
        sinp = 2.0 * (q.w * q.y - q.z * q.x)
        if abs(sinp) >= 1.0:
            pitch = math.copysign(math.pi / 2.0, sinp)
        else:
            pitch = math.asin(sinp)

        # Yaw (z-axis rotation)
        siny_cosp = 2.0 * (q.w * q.z + q.x * q.y)
        cosy_cosp = 1.0 - 2.0 * (q.y * q.y + q.z * q.z)
        yaw = math.atan2(siny_cosp, cosy_cosp)

        # 충전기 판정은 world 좌표로 한다 (spawn 자세를 더함). 화면에 내는 yaw 각도는 예전처럼 odom 기준
        c, s = math.cos(self.spawn_yaw), math.sin(self.spawn_yaw)
        self.robot_x = self.spawn_x + c * odom_x - s * odom_y
        self.robot_y = self.spawn_y + s * odom_x + c * odom_y
        self.robot_yaw = math.atan2(math.sin(yaw + self.spawn_yaw), math.cos(yaw + self.spawn_yaw))
        self.robot_roll_deg = math.degrees(roll)
        self.robot_pitch_deg = math.degrees(pitch)
        self.robot_yaw_deg = math.degrees(yaw)

        # Speed check
        vx = msg.twist.twist.linear.x
        wz = msg.twist.twist.angular.z
        self.is_moving = (abs(vx) > 0.01 or abs(wz) > 0.01)

    def _add_station_callback(self, msg: PoseStamped):
        sx = msg.pose.position.x
        sy = msg.pose.position.y
        q = msg.pose.orientation
        siny_cosp = 2.0 * (q.w * q.z + q.x * q.y)
        cosy_cosp = 1.0 - 2.0 * (q.y * q.y + q.z * q.z)
        syaw = math.atan2(siny_cosp, cosy_cosp)
        self.stations.append((sx, sy, syaw))
        self.get_logger().info(f'Added charging station at ({sx:.2f}, {sy:.2f}, yaw={math.degrees(syaw):.1f}°)')

    def _check_docking_contact(self) -> bool:
        """
        로봇의 전면 및 후면 접촉 지점이 임의의 충전스테이션 단자와 접촉했는지 판정합니다.
        """
        rx, ry, ryaw = self.robot_x, self.robot_y, self.robot_yaw

        # 로봇 접촉 후보점 (전면 범퍼/단자 +0.25m, 후면 범퍼/단자 -0.38m)
        front_contact = (rx + 0.25 * math.cos(ryaw), ry + 0.25 * math.sin(ryaw))
        rear_contact = (rx - 0.38 * math.cos(ryaw), ry - 0.38 * math.sin(ryaw))

        thresh = self.undock_dist_thresh if self.is_docked else self.dock_dist_thresh

        for sx, sy, syaw in self.stations:
            # 충전스테이션 전면 단자 위치 (스테이션 중심 기준 +X로 0.10m 돌출)
            station_terminal = (sx + 0.10 * math.cos(syaw), sy + 0.10 * math.sin(syaw))

            # 1) 전면 도킹 검사 (로봇 전면과 스테이션 전면이 마주봄: ryaw ≈ syaw + π)
            d_front = math.hypot(front_contact[0] - station_terminal[0], front_contact[1] - station_terminal[1])
            angle_diff_front = abs(math.atan2(math.sin(ryaw - (syaw + math.pi)), math.cos(ryaw - (syaw + math.pi))))

            if d_front < thresh and angle_diff_front < self.dock_angle_thresh:
                return True

            # 2) 후면 도킹 검사 (로봇 후면과 스테이션 전면이 마주봄: ryaw ≈ syaw)
            d_rear = math.hypot(rear_contact[0] - station_terminal[0], rear_contact[1] - station_terminal[1])
            angle_diff_rear = abs(math.atan2(math.sin(ryaw - syaw), math.cos(ryaw - syaw)))

            if d_rear < thresh and angle_diff_rear < self.dock_angle_thresh:
                return True

        return False

    def _update_and_publish(self):
        now = self.get_clock().now()
        dt = (now - self.last_update_time).nanoseconds / 1e9
        self.last_update_time = now

        if dt <= 0.0 or dt > 1.0:
            dt = 0.1

        # 도킹 접촉 상태 갱신
        docked_now = self._check_docking_contact()
        if docked_now != self.is_docked:
            self.is_docked = docked_now
            state_str = "DOCKING / CHARGING (Status: 2)" if self.is_docked else "UNDOCKED / NORMAL (Status: 1)"
            self.get_logger().info(f'Robot docking state changed: {state_str}')

        # 배터리 잔량 시뮬레이션
        if self.is_docked:
            if self.battery_pct < 100.0:
                self.battery_pct = min(100.0, self.battery_pct + self.charge_rate * dt)
                current = +3.5  # 충전 중 전류 +3.5A
            else:
                current = +0.2  # 완충 유지 전류 +0.2A
            
            voltage = 24.0 + 4.8 * (self.battery_pct / 100.0)  # 완충 시 28.8V
            docking_code = 2                                   # 2: 도킹/충전중
        else:
            discharge = self.discharge_rate * (2.5 if self.is_moving else 1.0)
            self.battery_pct = max(5.0, self.battery_pct - discharge * dt)
            voltage = 23.5 + 4.0 * (self.battery_pct / 100.0)  # 방전 시 23.5 ~ 27.5V
            current = -1.8 if self.is_moving else -0.8        # 방전 전류 음수
            docking_code = 1                                   # 1: 미도킹 일반상태

        # ── 토픽 발행 ──
        # 1) /docking_status
        msg_dock = Int32()
        msg_dock.data = int(docking_code)
        self.docking_status_pub.publish(msg_dock)

        # 2) /tetra_battery
        msg_bat = Int32()
        msg_bat.data = int(round(self.battery_pct))
        self.tetra_battery_pub.publish(msg_bat)

        # 3) /battery_voltage
        msg_volt = Float64()
        msg_volt.data = float(voltage)
        self.battery_voltage_pub.publish(msg_volt)

        # 4) /battery_current
        msg_curr = Float64()
        msg_curr.data = float(current)
        self.battery_current_pub.publish(msg_curr)

        # 5) /power_status
        msg_pwr = Int32()
        msg_pwr.data = 1
        self.power_status_pub.publish(msg_pwr)

        # 6) IMU Euler angles (/euler_roll, /euler_pitch, /euler_yaw)
        msg_roll = Float64()
        msg_roll.data = float(self.robot_roll_deg)
        self.euler_roll_pub.publish(msg_roll)

        msg_pitch = Float64()
        msg_pitch.data = float(self.robot_pitch_deg)
        self.euler_pitch_pub.publish(msg_pitch)

        msg_yaw = Float64()
        msg_yaw.data = float(self.robot_yaw_deg)
        self.euler_yaw_pub.publish(msg_yaw)

        # 7) Hardware status (/bumper_data, /emg_state, /servo_state)
        msg_bumper = Int32()
        msg_bumper.data = 0
        self.bumper_pub.publish(msg_bumper)

        msg_emg = Int32()
        msg_emg.data = 0
        self.emg_pub.publish(msg_emg)

        msg_servo = Int32()
        msg_servo.data = 1
        self.servo_pub.publish(msg_servo)

    def _power_data_callback(self, request, response):
        """power_data_read_cmd 서비스 콜백"""
        voltage_val = int((24.0 + 4.8 * (self.battery_pct / 100.0)) * 10)  # 28.8V -> 288
        
        response.d0_battery_voltage = voltage_val
        response.d1_system_current = 15  # 1.5A
        response.d2_charge_current = 35 if (self.is_docked and self.battery_pct < 99.5) else 0  # 3.5A
        response.d3_charge_signal = 14 if self.is_docked else 0
        response.d4_inport_status = 0
        response.d5_outport_status = 0
        response.d6_power_status = 63
        response.d7_charge_terminal_status = 1 if self.is_docked else 0
        response.d8_temperature0 = 295  # 29.5 °C
        response.d9_temperature1 = 280  # 28.0 °C
        response.d10_mobd_inport_status = 15
        response.d11_mobd_outport_status = 0
        response.command_result = True
        return response

    def _power_adc_callback(self, request, response):
        """power_adc_read_cmd 서비스 콜백"""
        response.d0_adc0 = int((24.0 + 4.8 * (self.battery_pct / 100.0)) * 100)
        response.d1_adc1 = 0
        response.d2_adc2 = 0
        response.d3_adc3 = 0
        response.d4_adc4 = 0
        response.d5_adc5 = 0
        response.d6_adc6 = 0
        response.d7_adc7 = 0
        response.command_result = True
        return response


def main(args=None):
    rclpy.init(args=args)
    node = SimPowerDockingManager()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    main()
