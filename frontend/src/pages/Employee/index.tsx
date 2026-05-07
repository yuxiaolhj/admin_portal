import { useState, useEffect } from 'react';
import { Card, Table, Space, Button, Input, message } from 'antd';
import { SyncOutlined, SearchOutlined } from '@ant-design/icons';
import { employeeApi } from '../../api';
import type { Employee } from '../../api';

export default function Employee() {
  const [loading, setLoading] = useState(false);
  const [data, setData] = useState<Employee[]>([]);
  const [searchText, setSearchText] = useState('');

  const fetchData = async () => {
    setLoading(true);
    try {
      const res = await employeeApi.getList(searchText || undefined);
      setData(Array.isArray(res.data) ? res.data : []);
    } catch {
      message.error('获取员工数据失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, []);

  const handleSync = async () => {
    setLoading(true);
    try {
      await employeeApi.sync();
      message.success(`同步成功`);
      fetchData();
    } catch {
      message.error('同步失败');
    } finally {
      setLoading(false);
    }
  };

  const columns = [
    { title: '工号', dataIndex: 'employee_id', key: 'employee_id' },
    { title: '姓名', dataIndex: 'name', key: 'name' },
    { title: '部门', dataIndex: 'department', key: 'department' },
    { title: '基本工资', dataIndex: 'base_salary', key: 'base_salary', render: (v: number) => `¥${v.toLocaleString()}` },
    { title: '绩效系数', dataIndex: 'performance_ratio', key: 'performance_ratio', render: (v: number) => v.toFixed(2) },
  ];

  return (
    <Card
      title="员工管理"
      extra={
        <Space>
          <Input
            placeholder="搜索员工..."
            prefix={<SearchOutlined />}
            value={searchText}
            onChange={(e) => setSearchText(e.target.value)}
            onPressEnter={fetchData}
            style={{ width: 200 }}
          />
          <Button icon={<SearchOutlined />} onClick={fetchData}>搜索</Button>
          <Button icon={<SyncOutlined />} type="primary" onClick={handleSync}>同步飞书</Button>
        </Space>
      }
    >
      <Table
        columns={columns}
        dataSource={data}
        rowKey="user_id"
        loading={loading}
        pagination={{ pageSize: 15 }}
      />
    </Card>
  );
}