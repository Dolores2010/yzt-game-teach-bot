type PlagiarismStatus = 'pending' | 'confirmed' | 'dismissed'

interface SimilarStudent {
  studentId: string
  studentName: string
  similarity: number
  code: string
}

interface PlagiarismRecord {
  id: string
  task_id: string
  student_a_id: string
  student_a_name: string
  student_b_id: string
  student_b_name: string
  code_similarity: number
  report_similarity: number
  combined_similarity: number
  risk_level: 'high' | 'medium' | 'low'
  status: PlagiarismStatus
  flagged: number
  review_note: string
  created_at: string
  updated_at: string
}

interface PlagiarismTask {
  id: number
  task_id: string
  assignment_id: string
  assignment_name?: string
  source_type?: string
  source_file_ids?: string
  status: 'processing' | 'completed' | 'failed'
  total_pairs: number
  high_risk_count: number
  medium_risk_count: number
  low_risk_count: number
  threshold: number
  code_weight: number
  report_weight: number
  file_path: string
  error_msg: string
  created_at: string
  completed_at: string
}

interface PlagiarismReport extends PlagiarismTask {
  pairs: PlagiarismRecord[]
}

interface AssignmentFile {
  id: number
  file_id: string
  file_name: string
  file_path: string
  file_size: number
  folder_id: string | null
  assignment_id: string
  assignment_name: string
  uploaded_by: string
  uploaded_at: string
  status: 'pending' | 'processed' | 'failed'
}

interface AssignmentFolder {
  id: number
  folder_id: string
  folder_name: string
  parent_id: string | null
  assignment_id: string
  created_at: string
  updated_at: string
  children?: AssignmentFolder[]
}

interface PlagiarismConfig {
  threshold: number
  code_weight: number
  report_weight: number
}

interface PlagiarismTemplate {
  id: number
  template_id: string
  template_name: string
  file_path: string
  created_at: string
}

interface PaginatedResponse<T> {
  total: number
  page: number
  page_size: number
  items: T[]
}
