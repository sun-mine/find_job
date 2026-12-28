package com.zhifan.service;

import com.zhifan.dto.ApplicationRequest.*;

public interface ApplicationService {
    void save(Save input);
    void change(Change input);
    boolean confirm(Confirmation input);
}
