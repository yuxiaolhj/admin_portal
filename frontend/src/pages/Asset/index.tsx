import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { Card, Table, Tag, Button, Space, Input, Modal, Form, message, Select, InputNumber, Row, Col } from 'antd';
import { PlusOutlined, QrcodeOutlined, SearchOutlined, SyncOutlined } from '@ant-design/icons';
import { assetApi } from '../../api';
import type { Asset } from '../../api';

export default function Asset() {
  const navigate = useNavigate();
  const [loading, setLoading] = useState(false);
  const [data, setData] = useState<Asset[]>([]);
  const [searchText, setSearchText] = useState('');
  const [statusFilter, setStatusFilter] = useState<string | undefined>();
  const [modalVisible, setModalVisible] = useState(false);
  const [form] = Form.useForm();

  const fetchData = async () => {
    setLoading(true);
    try {
      const res = await assetApi.getList({ status: statusFilter, keyword: searchText || undefined });
      setData(Array.isArray(res.data) ? res.data : []);
    } catch {
      message.error('获取资产数据失败');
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
      await assetApi.create({
        ...values,
        purchase_amount: values.purchase_amount,
        depreciation_months: values.depreciation_months || 60,
      });
      message.success('资产创建成功');
      setModalVisible(false);
      form.resetFields();
      fetchData();
    } catch (err: unknown) {
      if (err instanceof Error) message.error(err.message);
    }
  };

  const showQrCode = (asset: Asset) => {
    // 跳转到详情页（支持移动端盘点）
    navigate(`/asset/detail/${asset.id}`);
  };

  const statusMap: Record<string, { color: string; text: string }> = {
    normal: { color: 'success', text: '正常使用' },
    repair: { color: 'warning', text: '维修中' },
    scrapped: { color: 'error', text: '已报废' },
    borrowed: { color: 'processing', text: '外借中' },
  };

  const columns = [
    { title: '资产编码', dataIndex: 'code', key: 'code', width: 150 },
    { title: '资产名称', dataIndex: 'name', key: 'name' },
    { title: '类别', dataIndex: 'category', key: 'category', width: 100 },
    { title: '购置日期', dataIndex: 'purchase_date', key: 'purchase_date', width: 110 },
    { title: '原值', dataIndex: 'purchase_amount', key: 'purchase_amount', width: 100, render: (v: number) => `¥${v.toLocaleString()}` },
    { title: '当前值', dataIndex: 'current_value', key: 'current_value', width: 100, render: (v: number) => `¥${v.toLocaleString()}` },
    { title: '使用部门', dataIndex: 'location', key: 'location', width: 100 },
    { title: '状态', dataIndex: 'status', key: 'status', width: 100, render: (v: string) => <Tag color={statusMap[v]?.color}>{statusMap[v]?.text}</Tag> },
    { title: '操作', key: 'action', width: 100, render: (_: unknown, record: Asset) => (
      <Button size="small" icon={<QrcodeOutlined />} onClick={() => showQrCode(record)}>二维码</Button>
    )},
  ];

  return (
    <Card
      title="资产管理"
      extra={
        <Space>
          <Input
            placeholder="搜索资产..."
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
              { value: 'normal', label: '正常使用' },
              { value: 'repair', label: '维修中' },
              { value: 'scrapped', label: '已报废' },
            ]}
            style={{ width: 120 }}
          />
          <Button icon={<SyncOutlined />} onClick={fetchData}>刷新</Button>
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setModalVisible(true)}>新增资产</Button>
        </Space>
      }
    >
      <Table columns={columns} dataSource={data} rowKey="id" loading={loading} pagination={{ pageSize: 15 }} />

      <Modal
        title="新增资产"
        open={modalVisible}
        onOk={handleCreate}
        onCancel={() => { setModalVisible(false); form.resetFields(); }}
        width={600}
      >
        <Form form={form} layout="vertical">
          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="name" label="资产名称" rules={[{ required: true }]}>
                <Input />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="category" label="类别" rules={[{ required: true }]}>
                <Select options={[
                  { value: '电子产品', label: '电子产品' },
                  { value: '办公家具', label: '办公家具' },
                  { value: '生产设备', label: '生产设备' },
                  { value: '交通工具', label: '交通工具' },
                  { value: '其他', label: '其他' },
                ]} />
              </Form.Item>
            </Col>
          </Row>
          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="purchase_date" label="购置日期" rules={[{ required: true }]}>
                <Input type="date" />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="purchase_amount" label="购置金额" rules={[{ required: true }]}>
                <InputNumber style={{ width: '100%' }} min={0} precision={2} />
              </Form.Item>
            </Col>
          </Row>
          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="location" label="使用部门">
                <Input />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="custodian" label="保管人">
                <Input />
              </Form.Item>
            </Col>
          </Row>
          <Row gutter={16}>
            <Col span={12}>
              <Form.Item name="depreciation_months" label="折旧月数">
                <InputNumber style={{ width: '100%' }} min={1} defaultValue={60} />
              </Form.Item>
            </Col>
          </Row>
          <Form.Item name="specification" label="规格说明">
            <Input.TextArea rows={2} />
          </Form.Item>
          <Form.Item name="remarks" label="备注">
            <Input.TextArea rows={2} />
          </Form.Item>
        </Form>
      </Modal>
    </Card>
  );
}