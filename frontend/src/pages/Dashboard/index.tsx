import { useState, useEffect } from 'react';
import { Row, Col, Card, Statistic, Table, Tag, Typography, Select, Button, message } from 'antd';
import { SyncOutlined, CheckCircleOutlined, WarningOutlined, CloseCircleOutlined, TeamOutlined } from '@ant-design/icons';
import { attendanceApi, AttendanceRecord } from '../../api';

const { Title } = Typography;

export default function Dashboard() {
  const [loading, setLoading] = useState(false);
  const [data, setData] = useState<AttendanceRecord[]>([]);
  const [workMonth, setWorkMonth] = useState('2026-05');

  const fetchData = async () => {
    setLoading(true);
    try {
      const res = await attendanceApi.getReport(workMonth);
      setData(Array.isArray(res.data) ? res.data : []);
    } catch {
      message.error('获取数据失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, [workMonth]);

  const stats = {
    total: data.length,
    confirmed: data.filter((d) => d.confirmed).length,
    abnormal: data.filter((d) => d.absent_days > 0 || d.late_days > 0).length,
  };

  const columns = [
    { title: '姓名', dataIndex: 'name', key: 'name' },
    { title: '部门', dataIndex: 'department', key: 'department' },
    { title: '正常', dataIndex: 'normal_days', key: 'normal_days' },
    { title: '迟到', dataIndex: 'late_days', key: 'late_days', render: (v: number) => v > 0 ? <Tag color="orange">{v}天</Tag> : v },
    { title: '缺勤', dataIndex: 'absent_days', key: 'absent_days', render: (v: number) => v > 0 ? <Tag color="red">{v}天</Tag> : v },
    { title: '请假', dataIndex: 'leave_days', key: 'leave_days' },
    { title: '状态', dataIndex: 'confirmed', key: 'confirmed', render: (v: boolean) => v ? <Tag icon={<CheckCircleOutlined />} color="success">已确认</Tag> : <Tag icon={<WarningOutlined />} color="warning">待确认</Tag> },
  ];

  return (
    <div>
      <div style={{ marginBottom: 24, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <Title level={3} style={{ margin: 0 }}>考勤汇总大屏</Title>
        <div style={{ display: 'flex', gap: 12 }}>
          <Select
            value={workMonth}
            onChange={setWorkMonth}
            options={[
              { value: '2026-05', label: '2026年5月' },
              { value: '2026-04', label: '2026年4月' },
              { value: '2026-03', label: '2026年3月' },
            ]}
            style={{ width: 120 }}
          />
          <Button icon={<SyncOutlined />} onClick={fetchData} loading={loading}>
            刷新
          </Button>
        </div>
      </div>

      <Row gutter={16} style={{ marginBottom: 24 }}>
        <Col span={8}>
          <Card>
            <Statistic title="本月员工数" value={stats.total} prefix={<TeamOutlined />} />
          </Card>
        </Col>
        <Col span={8}>
          <Card>
            <Statistic title="已确认" value={stats.confirmed} prefix={<CheckCircleOutlined />} valueStyle={{ color: '#3f8600' }} />
          </Card>
        </Col>
        <Col span={8}>
          <Card>
            <Statistic title="异常考勤" value={stats.abnormal} prefix={<CloseCircleOutlined />} valueStyle={{ color: '#cf1322' }} />
          </Card>
        </Col>
      </Row>

      <Card title="考勤明细">
        <Table columns={columns} dataSource={data} rowKey="user_id" loading={loading} pagination={{ pageSize: 10 }} />
      </Card>
    </div>
  );
}