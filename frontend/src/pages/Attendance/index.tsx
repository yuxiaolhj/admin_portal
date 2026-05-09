import { useState, useEffect } from 'react';
import { Card, Table, Tag, Button, message, Space, Select } from 'antd';
import { SyncOutlined, CheckCircleOutlined, DownloadOutlined } from '@ant-design/icons';
import { attendanceApi, AttendanceRecord } from '../../api';

export default function Attendance() {
  const [loading, setLoading] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [data, setData] = useState<AttendanceRecord[]>([]);
  const [selectedMonth, setSelectedMonth] = useState('2026-03');
  const [selectedRows, setSelectedRows] = useState<AttendanceRecord[]>([]);

  const fetchData = async () => {
    setLoading(true);
    try {
      const res = await attendanceApi.getReport(selectedMonth);
      setData(Array.isArray(res.data) ? res.data : []);
    } catch (err) {
      message.error('获取考勤数据失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, [selectedMonth]);

  const handleSync = async () => {
    setSyncing(true);
    try {
      await attendanceApi.syncAndCalculate(selectedMonth);
      message.success('同步成功');
      fetchData();
    } catch (err) {
      message.error('同步失败');
    } finally {
      setSyncing(false);
    }
  };

  const handleDownloadExcel = () => {
    window.open(attendanceApi.downloadExcel(selectedMonth), '_blank');
  };

  const handleConfirm = async () => {
    if (selectedRows.length === 0) {
      message.warning('请先选择要确认的记录');
      return;
    }
    try {
      await attendanceApi.confirm({
        user_ids: selectedRows.map((r) => r.user_id),
        work_month: selectedMonth,
      });
      message.success('确认成功');
      fetchData();
    } catch (err) {
      message.error('确认失败');
    }
  };

  // 格式化天数显示：0.5 → "半天", 1.0 → "1天", 2.5 → "2.5天"
  const formatDays = (v: number) => {
    if (v === 0.5) return '半天';
    if (Number.isInteger(v)) return `${v}天`;
    return `${v}天`;
  };

  const columns = [
    { title: '姓名', dataIndex: 'name', key: 'name' },
    { title: '应出勤(天)', dataIndex: 'expected_work_days', key: 'expected_work_days', render: (v: number) => formatDays(v) },
    { title: '实际出勤(天)', dataIndex: 'normal_days', key: 'normal_days', render: (v: number) => formatDays(v) },
    { title: '迟到(天)', dataIndex: 'late_days', key: 'late_days', render: (v: number) => v > 0 ? <Tag color="orange">{v}</Tag> : v },
    { title: '迟到分钟', dataIndex: 'late_minutes_total', key: 'late_minutes_total', render: (v: number) => v > 0 ? <Tag color="orange">{v}分钟</Tag> : '-' },
    { title: '请假(天)', dataIndex: 'leave_days', key: 'leave_days', render: (v: number, record: AttendanceRecord) => {
      if (v === 0) return v;
      const types = record.leave_types || '';
      // 飞书API有时返回"default"作为请假类型，实际是未设置类型的请假
      const displayTypes = types.replace(/default:/g, '请假:').replace(/^default$/, '请假');
      return <Tag color="blue">{displayTypes || `${v}天`}</Tag>;
    }},
    { title: '缺勤(天)', dataIndex: 'absent_days', key: 'absent_days', render: (v: number) => v > 0 ? <Tag color="red">{formatDays(v)}</Tag> : v },
    { title: '考勤工资(元)', dataIndex: 'deduction_amount', key: 'deduction_amount', render: (v: number) => {
      if (v > 0) return <Tag color="green">+{v.toFixed(0)}</Tag>;  // 满勤奖
      if (v < 0) return <Tag color="red">{v.toFixed(0)}</Tag>;     // 迟到扣款
      return <Tag>0</Tag>;  // 无全勤奖也无扣款
    }},
    { title: '状态', dataIndex: 'confirmed', key: 'confirmed', render: (v: boolean) => v ? <Tag icon={<CheckCircleOutlined />} color="success">已确认</Tag> : <Tag color="warning">待确认</Tag> },
  ];

  const rowSelection = {
    selectedRowKeys: selectedRows.map((r) => r.user_id),
    onChange: (_: React.Key[], rows: AttendanceRecord[]) => setSelectedRows(rows),
  };

  return (
    <Card
      title="考勤管理"
      extra={
        <Space>
          <Select
            value={selectedMonth}
            onChange={setSelectedMonth}
            options={[
              { value: '2026-05', label: '2026年5月' },
              { value: '2026-04', label: '2026年4月' },
              { value: '2026-03', label: '2026年3月' },
            ]}
            style={{ width: 120 }}
          />
          <Button icon={<SyncOutlined />} onClick={handleSync} loading={syncing}>
            同步
          </Button>
          <Button icon={<DownloadOutlined />} onClick={handleDownloadExcel}>
            下载Excel
          </Button>
          <Button type="primary" onClick={handleConfirm} disabled={selectedRows.length === 0}>
            确认选中 ({selectedRows.length})
          </Button>
        </Space>
      }
    >
      <Table
        columns={columns}
        dataSource={data}
        rowKey="user_id"
        loading={loading}
        rowSelection={rowSelection}
        pagination={{ pageSize: 15 }}
      />
    </Card>
  );
}