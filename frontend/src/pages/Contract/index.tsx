import { useState, useEffect } from 'react';
import { Card, Table, Tag, Button, Space, Input, Select, Modal, Form, message, Row, Col, DatePicker } from 'antd';
import { PlusOutlined, SearchOutlined, WarningOutlined, ExclamationCircleOutlined } from '@ant-design/icons';
import { contractApi } from '../../api';
import type { Contract } from '../../api';

const { RangePicker } = DatePicker;

export default function Contract() {
  const [loading, setLoading] = useState(false);
  const [data, setData] = useState<Contract[]>([]);
  const [searchText, setSearchText] = useState('');
  const [statusFilter, setStatusFilter] = useState<string | undefined>();
  const [modalVisible, setModalVisible] = useState(false);
  const [form] = Form.useForm();

  const fetchData = async () => {
    setLoading(true);
    try {
      const res = await contractApi.getList({
        status: statusFilter,
        keyword: searchText || undefined,
      });
      setData(Array.isArray(res.data) ? res.data : []);
    } catch {
      message.error('获取合同数据失败');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, [statusFilter]);

  const handleSearch = () => {
    fetchData();
  };

  const handleCreate = async () => {
    try {
      const values = await form.validateFields();
      await contractApi.create({
        name: values.name,
        contract_type: values.contract_type,
        party_a: values.party_a,
        party_b: values.party_b,
        amount: values.amount,
        start_date: values.dateRange[0].format('YYYY-MM-DD'),
        end_date: values.dateRange[1].format('YYYY-MM-DD'),
        handler: values.handler,
        auto_remind_days: values.auto_remind_days || 30,
      });
      message.success('合同创建成功');
      setModalVisible(false);
      form.resetFields();
      fetchData();
    } catch {
      message.error('创建失败');
    }
  };

  const statusMap: Record<string, { color: string; text: string }> = {
    normal: { color: 'success', text: '正常' },
    expiring: { color: 'warning', text: '即将到期' },
    expired: { color: 'error', text: '已到期' },
    terminated: { color: 'default', text: '已终止' },
  };

  const columns = [
    { title: '合同编号', dataIndex: 'contract_no', key: 'contract_no', width: 150 },
    { title: '合同名称', dataIndex: 'name', key: 'name' },
    { title: '类型', dataIndex: 'contract_type_text', key: 'contract_type_text', width: 100 },
    { title: '签约方', dataIndex: 'party_b', key: 'party_b', width: 150 },
    { title: '金额(元)', dataIndex: 'amount', key: 'amount', width: 120, render: (v: number) => `¥${v.toLocaleString()}` },
    { title: '到期日期', dataIndex: 'end_date', key: 'end_date', width: 110 },
    { title: '经办人', dataIndex: 'handler', key: 'handler', width: 80 },
    { title: '状态', dataIndex: 'status', key: 'status', width: 100, render: (v: string) => (
      <Tag color={statusMap[v]?.color} icon={v === 'expiring' ? <WarningOutlined /> : v === 'expired' ? <ExclamationCircleOutlined /> : undefined}>
        {statusMap[v]?.text}
      </Tag>
    )},
    { title: '操作', key: 'action', width: 120, render: () => (
      <Space>
        <Button size="small">查看</Button>
        <Button size="small">续签</Button>
      </Space>
    )},
  ];

  return (
    <Card
      title="合同管理"
      extra={
        <Space>
          <Input
            placeholder="搜索合同..."
            prefix={<SearchOutlined />}
            value={searchText}
            onChange={(e) => setSearchText(e.target.value)}
            onPressEnter={handleSearch}
            style={{ width: 200 }}
          />
          <Select
            placeholder="状态筛选"
            allowClear
            value={statusFilter}
            onChange={setStatusFilter}
            options={[
              { value: 'normal', label: '正常' },
              { value: 'expiring', label: '即将到期' },
              { value: 'expired', label: '已到期' },
              { value: 'terminated', label: '已终止' },
            ]}
            style={{ width: 120 }}
          />
          <Button icon={<SearchOutlined />} onClick={handleSearch}>搜索</Button>
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setModalVisible(true)}>新增合同</Button>
        </Space>
      }
    >
      <Table columns={columns} dataSource={data} rowKey="id" loading={loading} pagination={{ pageSize: 15 }} />

      <Modal
        title="新增合同"
        open={modalVisible}
        onOk={handleCreate}
        onCancel={() => { setModalVisible(false); form.resetFields(); }}
        width={600}
      >
        <Form form={form} layout="vertical">
          <Form.Item name="name" label="合同名称" rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="contract_type" label="合同类型" rules={[{ required: true }]}>
                <Select options={[
                  { value: 'labor', label: '劳动合同' },
                  { value: 'lease', label: '租赁合同' },
                  { value: 'purchase', label: '采购合同' },
                  { value: 'service', label: '服务合同' },
                  { value: 'other', label: '其他' },
                ]} />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="amount" label="合同金额" rules={[{ required: true }]}>
                <Input type="number" min={0} />
              </Form.Item>
            </Col>
          </Row>
          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="party_a" label="甲方" rules={[{ required: true }]}>
                <Input />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="party_b" label="乙方" rules={[{ required: true }]}>
                <Input />
              </Form.Item>
            </Col>
          </Row>
          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="dateRange" label="合同期限" rules={[{ required: true }]}>
                <RangePicker style={{ width: '100%' }} />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="auto_remind_days" label="提前提醒(天)">
                <Input type="number" defaultValue={30} min={1} />
              </Form.Item>
            </Col>
          </Row>
          <Form.Item name="handler" label="经办人">
            <Input />
          </Form.Item>
        </Form>
      </Modal>
    </Card>
  );
}