package com.shop.web;

import com.shop.config.ApiPaths;
import com.shop.service.ProductService;
import java.util.List;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping(ApiPaths.PRODUCTS)
public class ProductController {
    private final ProductService service;

    public ProductController(ProductService service) { this.service = service; }

    @GetMapping
    public List<String> list() { return service.findAll(); }

    @GetMapping("/{id}")
    public String get(@PathVariable Long id) { return service.findById(id); }

    @PutMapping("/{id}")
    public String update(@PathVariable Long id, @RequestBody String body) { return service.save(id, body); }

    @PostMapping("/{id}" + ApiPaths.IMAGE)
    public String uploadImage(@PathVariable Long id, @RequestBody String file) { return service.save(id, file); }

    @DeleteMapping("/{id}")
    public void delete(@PathVariable Long id) { service.delete(id); }
}
