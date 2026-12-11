package com.shop.service;

import java.util.List;
import org.springframework.stereotype.Service;

@Service
public class ProductService {
    public List<String> findAll() { return List.of(); }
    public String findById(Long id) { return "p" + id; }
    public String save(Long id, String body) { return body; }
    public void delete(Long id) { }
}
