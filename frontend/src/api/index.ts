import axios from 'axios';

const api = axios.create({
  baseURL: '/',
  timeout: 30000,
});

api.interceptors.response.use(
  (response) => response.data,
  (error) => {
    console.error('API Error:', error);
    return Promise.reject(error);
  }
);

// ========== 考勤相关 ==========

export interface AttendanceRecord {
  user_id: string;
  name: string;
  expected_work_days: number;
  normal_days: number;
  late_days: number;
  absent_days: number;
  leave_days: number;
  leave_types: string;
  late_minutes_total: number;
  deduction_amount: number;
  confirmed: boolean;
  work_month: string;
}

export const attendanceApi = {
  getReport: (workMonth: string) =>
    api.get<{ status: string; work_month: string; total: number; data: AttendanceRecord[] }>(
      `/api/report/attendance/${workMonth}`
    ),
  confirm: (req: { user_ids: string[]; work_month: string }) =>
    api.post<{ status: string; updated: number }>('/api/report/confirm', req),
  syncWorkflow: (workMonth: string) =>
    api.post<{ status: string; work_month: string; steps: object }>(
      `/api/workflow/monthly-sync/${workMonth}`
    ),
  downloadExcel: (workMonth: string) =>
    `${api.defaults.baseURL}/api/report/attendance/${workMonth}/excel`,
  syncAndCalculate: async (workMonth: string) => {
    // 一键同步：先同步考勤，再计算汇总
    await api.post(`/api/sync/attendance/${workMonth}`);
    await api.post(`/api/calculate/${workMonth}`);
    return true;
  },
};

// ========== 员工相关 ==========

export interface Employee {
  user_id: string;
  name: string;
  department: string;
  employee_id: string;
  base_salary: number;
  performance_ratio: number;
}

export const employeeApi = {
  getList: (keyword?: string) =>
    api.get<{ status: string; total: number; data: Employee[] }>('/api/employee', { params: { keyword } }),
  sync: () =>
    api.post<{ status: string; synced: number }>('/api/sync/employees'),
};

// ========== 工资相关 ==========

export interface SalaryRecord {
  user_id: string;
  name: string;
  department: string;
  base_salary: number;
  performance_amount: number;
  attendance_deduction: number;
  travel_allowance: number;
  other_allowance: number;
  tax_amount: number;
  net_salary: number;
  confirmed: boolean;
  sent: boolean;
  work_month: string;
}

export const salaryApi = {
  calculate: (workMonth: string) =>
    api.post<{ status: string; total: number; calculated: number; data: SalaryRecord[] }>(
      `/api/salary/calculate/${workMonth}`
    ),
  getReport: (workMonth: string) =>
    api.get<{ status: string; work_month: string; total: number; data: SalaryRecord[] }>(
      `/api/salary/report/${workMonth}`
    ),
  confirm: (req: { user_ids: string[]; work_month: string }) =>
    api.post<{ status: string; updated: number }>('/api/salary/confirm', req),
  sendMessages: (workMonth: string) =>
    api.post<{ status: string; total: number; success: number; failed: number }>(
      `/api/message/salary/${workMonth}`
    ),
};

// ========== 资产管理 ==========

export interface Asset {
  id: number;
  code: string;
  name: string;
  category: string;
  specification?: string;
  purchase_date?: string;
  purchase_amount: number;
  depreciation_months: number;
  current_value: number;
  location: string;
  custodian: string;
  status: string;
  status_text: string;
  qr_code?: string;
  remarks?: string;
}

export interface AssetStatistics {
  total: number;
  normal: number;
  repair: number;
  scrapped: number;
  total_value: number;
  current_value: number;
  total_depreciation: number;
}

export const assetApi = {
  create: (data: {
    name: string;
    category: string;
    purchase_date: string;
    purchase_amount: number;
    location?: string;
    custodian?: string;
    specification?: string;
    depreciation_months?: number;
    remarks?: string;
  }) => api.post<{ status: string; id: number; code: string; qr_code: string }>('/asset', data),

  getList: (params?: { status?: string; category?: string; keyword?: string }) =>
    api.get<{ status: string; total: number; data: Asset[] }>('/asset', { params }),

  getOne: (id: number) =>
    api.get<{ status: string; data: Asset }>(`/asset/${id}`),

  update: (id: number, data: Partial<Asset>) =>
    api.put<{ status: string }>(`/asset/${id}`, data),

  reportRepair: (id: number, data: { report_user: string; description: string }) =>
    api.post<{ status: string; repair_id: number }>(`/asset/${id}/repair`, data),

  getStatistics: () =>
    api.get<{ status: string; data: AssetStatistics }>('/asset/statistics'),
};

// ========== 合同管理 ==========

export interface Contract {
  id: number;
  contract_no: string;
  name: string;
  contract_type: string;
  contract_type_text: string;
  party_a: string;
  party_b: string;
  amount: number;
  start_date?: string;
  end_date?: string;
  status: string;
  status_text: string;
  handler?: string;
  file_url?: string;
  auto_remind_days: number;
  remarks?: string;
}

export interface ContractStatistics {
  total: number;
  expiring: number;
  expired: number;
  total_amount: number;
}

export const contractApi = {
  create: (data: {
    name: string;
    contract_type: string;
    party_a: string;
    party_b: string;
    amount: number;
    start_date: string;
    end_date: string;
    handler?: string;
    file_url?: string;
    remarks?: string;
    auto_remind_days?: number;
  }) => api.post<{ status: string; id: number; contract_no: string }>('/contract', data),

  getList: (params?: { status?: string; contract_type?: string; keyword?: string }) =>
    api.get<{ status: string; total: number; data: Contract[] }>('/contract', { params }),

  getOne: (id: number) =>
    api.get<{ status: string; data: Contract }>(`/contract/${id}`),

  update: (id: number, data: Partial<Contract>) =>
    api.put<{ status: string }>(`/contract/${id}`, data),

  terminate: (id: number, remarks?: string) =>
    api.post<{ status: string }>(`/contract/${id}/terminate`, null, { params: { remarks } }),

  getExpiring: (days?: number) =>
    api.get<{ status: string; total: number; data: Contract[] }>('/contract/expiring', { params: { days } }),

  getStatistics: () =>
    api.get<{ status: string; data: ContractStatistics }>('/contract/statistics'),
};

export default api;